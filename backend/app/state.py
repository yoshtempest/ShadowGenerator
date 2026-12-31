"""Container de dependências da aplicação (criado uma vez por processo)."""

from __future__ import annotations

from app.config import Settings
from app.database import Database
from app.engine.base import Engine
from app.engine.comfy_engine import ComfyEngine
from app.services.events import EventBus
from app.services.generation_queue import GenerationQueue
from app.services.models import ModelCatalog
from app.services.storage import ImageStorage
from app.services.tempest_search import TempestSearchService


class AppState:
    def __init__(
        self,
        settings: Settings,
        engine: Engine | None = None,
        tempest: TempestSearchService | None = None,
    ) -> None:
        self.settings = settings
        settings.ensure_directories()
        self.db = Database(settings.database_url)
        self.events = EventBus()
        self.catalog = ModelCatalog(settings.resolved_models_dir, settings.default_model)
        self.storage = ImageStorage(settings)
        self.tempest = tempest or TempestSearchService(settings)
        self.engine: Engine = engine or ComfyEngine(settings)
        self.queue = GenerationQueue(
            settings=settings,
            db=self.db,
            engine=self.engine,
            storage=self.storage,
            events=self.events,
            catalog=self.catalog,
            tempest=self.tempest,
        )

    async def start(self) -> None:
        self.settings.ensure_directories()
        await self.db.init()
        await self.engine.start()
        await self.queue.start()
        await self.queue.check_engine_health()

    async def stop(self) -> None:
        await self.queue.stop()
        await self.engine.close()
        await self.tempest.close()
        await self.db.dispose()
