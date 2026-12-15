from playwright.async_api import async_playwright

class BrowserManager:
    def __init__(self, settings):
        self.settings = settings
        self.playwright = self.browser = self.context = self.page = None

    async def start(self):
        self.playwright = await async_playwright().start()
        engine = getattr(self.playwright, self.settings.browser, None)
        if engine is None:
            raise ValueError(f"Unsupported browser: {self.settings.browser}")
        self.browser = await engine.launch(headless=self.settings.headless)
        context_args = {}
        state = self.settings.storage_state
        if self.settings.use_saved_auth and state.exists():
            context_args["storage_state"] = str(state)
        self.context = await self.browser.new_context(**context_args)
        self.context.set_default_timeout(self.settings.action_timeout_ms)
        self.page = await self.context.new_page()
        return self.page

    async def get_storage_state(self):
        """Return Playwright storage state without writing it to disk."""
        return await self.context.storage_state()

    async def close(self):
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
