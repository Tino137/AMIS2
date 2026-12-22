from __future__ import annotations

import logging
from datetime import timezone
from dataclasses import asdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from sqlalchemy import select, text

from .auth import RateLimiter, rate_limit, require_api_key
from .db import Base, engine, session_scope
from .logging_config import configure_logging
from .schemas import DecisionResponse, OpportunityCreate, OpportunityResponse
from .service import OpportunityService
from .market_models import DiscoveryCandidate, MarketObservation
from .market_schemas import (
    AssetClass,
    DiscoveryResponse,
    FeatureResponse,
    ObservationBatch,
    ObservationIngestResponse,
)
from .market_service import ingest_observations
from .futures_continuity import FuturesContractBar, build_additively_back_adjusted_series
from .features import calculate_features
from .discovery import discover_candidates
from .settings import get_settings, load_risk_config
from .execution_runtime import build_default_execution_gateway
from .execution_api import router as execution_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.environment != "production":
        try:
            Base.metadata.create_all(bind=engine)
        except Exception:
            logger.exception("database initialization failed; service will remain unhealthy")
    application.state.rate_limiter = RateLimiter(
        settings.rate_limit_requests, settings.rate_limit_window_seconds
    )
    application.state.opportunity_service = OpportunityService(load_risk_config())
    # Fail-closed paper gateway: no order can pass until a real governor is configured.
    application.state.execution_gateway = build_default_execution_gateway()
    yield


app = FastAPI(title="AMIS Market & Intelligence API", version="0.2.0", lifespan=lifespan)
app.include_router(execution_router, dependencies=[Depends(require_api_key), Depends(rate_limit)])


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except Exception:
        logger.exception("health check failed")
        raise HTTPException(status_code=503, detail="service unavailable") from None


@app.post(
    "/v1/opportunities",
    response_model=OpportunityResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["opportunities"],
)
def create_opportunity(
    payload: OpportunityCreate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(min_length=16, max_length=128),
) -> OpportunityResponse:
    service: OpportunityService = request.app.state.opportunity_service
    with session_scope() as session:
        opportunity, replayed = service.create(session, payload, idempotency_key)
        if replayed:
            response.status_code = status.HTTP_200_OK
        return OpportunityResponse.model_validate(opportunity)


@app.get(
    "/v1/opportunities",
    response_model=list[OpportunityResponse],
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["opportunities"],
)
def list_opportunities(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[OpportunityResponse]:
    service: OpportunityService = request.app.state.opportunity_service
    with session_scope() as session:
        return [
            OpportunityResponse.model_validate(item)
            for item in service.list_opportunities(session, limit, offset)
        ]


@app.get(
    "/v1/opportunities/{opportunity_id}",
    response_model=OpportunityResponse,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["opportunities"],
)
def get_opportunity(opportunity_id: str, request: Request) -> OpportunityResponse:
    service: OpportunityService = request.app.state.opportunity_service
    with session_scope() as session:
        opportunity = service.get(session, opportunity_id)
        if opportunity is None:
            raise HTTPException(status_code=404, detail="opportunity not found")
        return OpportunityResponse.model_validate(opportunity)


@app.post(
    "/v1/opportunities/{opportunity_id}/decision",
    response_model=DecisionResponse,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["opportunities"],
)
def screen_opportunity(opportunity_id: str, request: Request) -> DecisionResponse:
    service: OpportunityService = request.app.state.opportunity_service
    with session_scope() as session:
        opportunity = service.get(session, opportunity_id)
        if opportunity is None:
            raise HTTPException(status_code=404, detail="opportunity not found")
        decision, reasons = service.decision(opportunity)
        return DecisionResponse(
            opportunity_id=opportunity.id,
            decision=decision,
            expected_value=opportunity.expected_value,
            composite_score=opportunity.composite_score,
            reasons=reasons,
        )


@app.post(
    "/v1/market/observations",
    response_model=ObservationIngestResponse,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["market-data"],
)
def ingest_market_observations(payload: ObservationBatch) -> ObservationIngestResponse:
    with session_scope() as session:
        return ingest_observations(session, payload)


@app.get(
    "/v1/market/{symbol}/features",
    response_model=FeatureResponse,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["market-data"],
)
def market_features(
    symbol: str,
    asset_class: AssetClass = Query(...),
    venue: str = Query(default="UNKNOWN", min_length=1, max_length=80),
    timeframe: str = Query(default="1d", pattern=r"^(1m|5m|15m|30m|1h|4h|1d|1w|1mo)$"),
) -> FeatureResponse:
    with session_scope() as session:
        rows = list(
            session.scalars(
                select(MarketObservation)
                .where(
                    MarketObservation.symbol == symbol,
                    MarketObservation.asset_class == asset_class,
                    MarketObservation.venue == venue,
                    MarketObservation.timeframe == timeframe,
                )
                .order_by(MarketObservation.observed_at.desc())
                .limit(5000)
            )
        )
        if not rows:
            raise HTTPException(status_code=404, detail="market observations not found")
        rows.reverse()
        return FeatureResponse.model_validate(calculate_features(rows))


@app.get(
    "/v1/market/futures/continuous/{root_symbol}",
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["market-data"],
)
def continuous_futures_series(
    root_symbol: str,
    contract_symbols: list[str] = Query(..., min_length=2, max_length=12),
    source: str = Query(..., min_length=1, max_length=120),
    timeframe: str = Query(default="1d", pattern=r"^(1m|5m|15m|30m|1h|4h|1d|1w|1mo)$"),
    roll_days_before_expiry: int = Query(default=5, ge=0, le=60),
) -> dict[str, object]:
    requested = [symbol.strip() for symbol in contract_symbols]
    normalized_root = root_symbol.strip().upper()
    if (
        not normalized_root
        or len(set(requested)) != len(requested)
        or any(not symbol.upper().startswith(normalized_root) for symbol in requested)
    ):
        raise HTTPException(status_code=422, detail="root symbol and matching unique contract symbols are required")
    with session_scope() as session:
        rows = list(session.scalars(
            select(MarketObservation).where(
                MarketObservation.asset_class == "future",
                MarketObservation.source == source,
                MarketObservation.timeframe == timeframe,
                MarketObservation.symbol.in_(requested),
            ).order_by(MarketObservation.observed_at.asc())
        ))
    found = {row.symbol for row in rows}
    missing = sorted(set(requested) - found)
    if missing:
        raise HTTPException(status_code=404, detail={"missing_contracts": missing})
    if len({row.venue for row in rows}) != 1 or len({row.quote_currency for row in rows}) != 1:
        raise HTTPException(status_code=422, detail="contracts must share one venue and quote currency")
    if len({row.contract_multiplier for row in rows}) != 1:
        raise HTTPException(status_code=422, detail="contracts must share one contract multiplier")
    bars = [
        FuturesContractBar(
            contract_symbol=row.symbol,
            expiry_date=row.expiry_date,
            observed_at=(
                row.observed_at.replace(tzinfo=timezone.utc)
                if row.observed_at.tzinfo is None
                else row.observed_at
            ),
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume,
        )
        for row in rows
        if row.expiry_date is not None
    ]
    try:
        series, rolls = build_additively_back_adjusted_series(
            bars, root_symbol=root_symbol, roll_days_before_expiry=roll_days_before_expiry
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "root_symbol": normalized_root,
        "adjustment_method": "additive_back_adjustment",
        "bars": [asdict(item) for item in series],
        "rolls": [asdict(item) for item in rolls],
    }


@app.post(
    "/v1/discovery/{symbol}",
    response_model=list[DiscoveryResponse],
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["discovery"],
)
def run_discovery(
    symbol: str,
    asset_class: str = Query(..., min_length=3, max_length=20),
    venue: str = Query(default="UNKNOWN", min_length=1, max_length=80),
    timeframe: str = Query(default="1d", pattern=r"^(1m|5m|15m|30m|1h|4h|1d|1w|1mo)$"),
) -> list[DiscoveryResponse]:
    risk_config = load_risk_config()
    with session_scope() as session:
        candidates = discover_candidates(
            session,
            symbol,
            asset_class=asset_class,
            venue=venue,
            timeframe=timeframe,
            target_annualized_volatility=risk_config.target_annualized_volatility,
            min_volatility_scale=risk_config.min_volatility_scale,
            max_position_exposure_fraction=risk_config.max_single_allocation_fraction,
        )
        return [DiscoveryResponse.model_validate(item) for item in candidates]


@app.get(
    "/v1/discovery",
    response_model=list[DiscoveryResponse],
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
    tags=["discovery"],
)
def list_discovery(
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)
) -> list[DiscoveryResponse]:
    with session_scope() as session:
        statement = (
            select(DiscoveryCandidate)
            .order_by(DiscoveryCandidate.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [DiscoveryResponse.model_validate(item) for item in session.scalars(statement)]
