from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from app.config import SCREENSHOT_DIR, settings
from app.core.extrator import extrair_data_encerramento
from app.core.models import ProcessLookupResult, ProcessStatus


@dataclass(frozen=True)
class Selectors:
    menu_atualizacao_texto: str = "Atualização do Andamento dos Processos"
    texto_encerrado: str = "Processo Encerrado"
    texto_ativo: str = "Processo Ativo"


class GCPJClient:
    def __init__(self) -> None:
        self.selectors = Selectors()
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._update_page_ready: bool = False

    def __enter__(self) -> "GCPJClient":
        self._playwright = sync_playwright().start()
        self._browser = self._connect()
        self._context, self._page = self._find_gcpj_page()
        print("[GCPJ] URL selecionada:", self._page.url, flush=True)
        print("[GCPJ] Título selecionado:", self._page.title(), flush=True)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._playwright:
            self._playwright.stop()

    def _connect(self) -> Browser:
        if not self._playwright:
            raise RuntimeError("Playwright não iniciado.")
        if settings.browser_mode == "cdp":
            browser = self._playwright.chromium.connect_over_cdp(settings.remote_debugging_url)
            if not browser.contexts:
                raise RuntimeError(
                    "Nenhum contexto encontrado no Chrome remoto. "
                    "Abra o Chrome com --remote-debugging-port=9222 e acesse o GCPJ manualmente primeiro."
                )
            return browser
        raise RuntimeError("Modo de navegador não suportado. Use BROWSER_MODE=cdp.")

    def _find_gcpj_page(self) -> tuple[BrowserContext, Page]:
        if not self._browser:
            raise RuntimeError("Navegador não inicializado.")

        candidatos: list[tuple[BrowserContext, Page]] = []
        for context in self._browser.contexts:
            for page in context.pages:
                url = (page.url or "").lower()
                title = ""
                try:
                    title = (page.title() or "").lower()
                except Exception:
                    pass
                if "juridico8.bradesco.com.br/gcpj" in url:
                    candidatos.append((context, page))
                elif "gcpj" in title and "bradesco" in title:
                    candidatos.append((context, page))

        if not candidatos:
            raise RuntimeError(
                "Nenhuma aba do GCPJ foi encontrada. "
                "Deixe a aba do Bradesco aberta no Chrome com a porta 9222."
            )

        context, page = candidatos[0]
        page.bring_to_front()
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(500)
        return context, page

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Página do GCPJ não encontrada.")
        return self._page

    @property
    def context(self) -> BrowserContext:
        if not self._context:
            raise RuntimeError("Contexto do navegador não encontrado.")
        return self._context

    def _normalizar_gcpj(self, gcpj: str) -> str:
        valor = str(gcpj).strip()
        if valor.endswith(".0"):
            valor = valor[:-2]
        return valor

    def _fechar_popups_residuais(self) -> None:
        """Fecha qualquer popup que tenha ficado aberto de uma consulta anterior."""
        try:
            paginas_abertas = {p for ctx in self._browser.contexts for p in ctx.pages}
            for p in paginas_abertas:
                if p != self._page:
                    try:
                        p.close()
                        print("[GCPJ] Popup residual fechado antes de iniciar consulta.", flush=True)
                    except Exception:
                        pass
        except Exception:
            pass

    def _find_menu_in_frames(self):
        for frame in self.page.frames:
            try:
                locator = frame.locator("a", has_text=self.selectors.menu_atualizacao_texto).first
                locator.wait_for(state="visible", timeout=2000)
                print("[GCPJ] Menu encontrado no frame:", frame.url or "<sem url>", flush=True)
                return frame, locator
            except (PlaywrightTimeoutError, Error):
                continue
        raise RuntimeError("Menu 'Atualização do Andamento dos Processos' não encontrado.")

    def _find_textbox_in_frames(self):
        """Encontra o campo de busca, ignorando campos readonly e disabled."""
        for frame in self.page.frames:
            for locator in [
                frame.locator("input[type='text']:not([readonly]):not([disabled])").first,
                frame.locator("input:not([type]):not([readonly]):not([disabled])").first,
            ]:
                try:
                    locator.wait_for(state="visible", timeout=700)
                    print("[GCPJ] Campo texto encontrado no frame:", frame.url or "<sem url>", flush=True)
                    return frame, locator
                except (PlaywrightTimeoutError, Error):
                    continue
        raise RuntimeError("Campo de número do processo não encontrado.")

    def _find_pesquisar_button_in_frames(self):
        for frame in self.page.frames:
            for locator in [
                frame.locator("input[value*='pesquisar' i]").first,
                frame.locator("button", has_text="pesquisar").first,
                frame.get_by_role("button", name="pesquisar").first,
            ]:
                try:
                    locator.wait_for(state="visible", timeout=700)
                    print("[GCPJ] Botão pesquisar encontrado no frame:", frame.url or "<sem url>", flush=True)
                    return frame, locator
                except (PlaywrightTimeoutError, Error):
                    continue
        raise RuntimeError("Botão pesquisar não encontrado.")

    def _find_voltar_button_in_frames(self):
        """Encontra o botão voltar na Tela 1 (resultado da busca)."""
        for frame in self.page.frames:
            for locator in [
                frame.locator("input[value*='voltar' i]").first,
                frame.locator("button", has_text="voltar").first,
                frame.locator("a", has_text="voltar").first,
            ]:
                try:
                    locator.wait_for(state="visible", timeout=1500)
                    print("[GCPJ] Botão voltar encontrado no frame:", frame.url or "<sem url>", flush=True)
                    return frame, locator
                except (PlaywrightTimeoutError, Error):
                    continue
        raise RuntimeError("Botão voltar não encontrado.")

    def ensure_update_page_ready(self) -> None:
        """Garante que estamos na Tela 2 (campo de busca visível)."""
        if self._update_page_ready:
            try:
                self._find_textbox_in_frames()
                return
            except RuntimeError:
                self._update_page_ready = False

        self.page.bring_to_front()
        self.page.wait_for_load_state("domcontentloaded")

        try:
            self._find_textbox_in_frames()
            self._update_page_ready = True
            return
        except RuntimeError:
            pass

        _, menu = self._find_menu_in_frames()
        menu.click()
        self.page.wait_for_load_state("domcontentloaded")
        self.page.wait_for_timeout(500)
        self._update_page_ready = True

    def search_process(self, gcpj: str) -> None:
        gcpj = self._normalizar_gcpj(gcpj)

        _, field = self._find_textbox_in_frames()
        field.click()
        field.fill(gcpj)

        _, botao = self._find_pesquisar_button_in_frames()
        botao.click()

        self.page.wait_for_load_state("domcontentloaded")
        self.page.wait_for_timeout(500)

    def open_process_detail(self, gcpj: str) -> Page:
        gcpj = self._normalizar_gcpj(gcpj)

        process_link = None
        for frame in self.page.frames:
            try:
                locator = frame.locator("a", has_text=gcpj).first
                locator.wait_for(state="visible", timeout=2000)
                process_link = locator
                print("[GCPJ] Link do processo encontrado no frame:", frame.url or "<sem url>", flush=True)
                break
            except (PlaywrightTimeoutError, Error):
                continue

        if not process_link:
            raise RuntimeError(f"Link do processo {gcpj} não encontrado.")

        # Captura páginas de TODOS os contextos antes do clique
        existing_pages = {p for ctx in self._browser.contexts for p in ctx.pages}

        process_link.click()

        # Tenta até 3 vezes com 700ms de intervalo (total 2.1s de espera)
        new_pages = []
        for tentativa in range(3):
            self.page.wait_for_timeout(700)
            all_pages = {p for ctx in self._browser.contexts for p in ctx.pages}
            new_pages = list(all_pages - existing_pages)
            if new_pages:
                print(f"[GCPJ] Popup encontrado na tentativa {tentativa + 1}.", flush=True)
                break

        if not new_pages:
            raise RuntimeError("Popup de detalhe do processo não foi aberto.")

        detail_page = new_pages[0]
        detail_page.bring_to_front()
        detail_page.wait_for_load_state("domcontentloaded")
        detail_page.wait_for_timeout(300)
        return detail_page

    def return_to_search_page(self) -> None:
        """
        Fluxo: fecha popup → clica 'voltar' na Tela 1 → chega na Tela 2.
        Se não achar o voltar, navega pelo menu.
        """
        self.page.bring_to_front()
        self.page.wait_for_load_state("domcontentloaded")

        try:
            _, voltar = self._find_voltar_button_in_frames()
            voltar.click()
            self.page.wait_for_load_state("domcontentloaded")
            self.page.wait_for_timeout(400)
            print("[GCPJ] Voltou para a tela de busca.", flush=True)
            self._update_page_ready = True
        except RuntimeError:
            print("[GCPJ] Botão voltar não encontrado, navegando pelo menu.", flush=True)
            self._update_page_ready = False
            self.ensure_update_page_ready()

    def consult(self, gcpj: str) -> ProcessLookupResult:
        gcpj = self._normalizar_gcpj(gcpj)
        detail_page: Optional[Page] = None

        # Fecha qualquer popup residual antes de iniciar a consulta
        self._fechar_popups_residuais()
        self._update_page_ready = False  # força verificar onde está após limpeza

        try:
            self.ensure_update_page_ready()
            self.search_process(gcpj)
            detail_page = self.open_process_detail(gcpj)

            # Lê texto de todos os frames do popup (resolve frameset do GCPJ)
            textos = []
            for frame in detail_page.frames:
                try:
                    txt = frame.evaluate("document.body ? document.body.innerText : ''")
                    if txt and txt.strip():
                        textos.append(txt.strip())
                except Exception:
                    continue
            body_text = "\n".join(textos)

            if not body_text:
                raise RuntimeError("Não foi possível ler o conteúdo da página de detalhe.")

            print("[GCPJ] Texto capturado (início):", repr(body_text[:300]), flush=True)

            if self.selectors.texto_ativo in body_text:
                result = ProcessLookupResult(
                    gcpj=gcpj,
                    status=ProcessStatus.ativo,
                    observacao="Processo ativo; coluna de data não foi alterada.",
                )
            else:
                data = extrair_data_encerramento(body_text)
                if data:
                    result = ProcessLookupResult(
                        gcpj=gcpj,
                        status=ProcessStatus.encerrado,
                        data_encerramento=data,
                        observacao=f"Processo encerrado em {data}.",
                    )
                else:
                    result = ProcessLookupResult(
                        gcpj=gcpj,
                        status=ProcessStatus.nao_identificado,
                        observacao="Status não identificado automaticamente.",
                    )

            # Fecha o popup
            detail_page.close()
            detail_page = None

            # Clica em "voltar" na Tela 1 para voltar à Tela 2 (busca)
            self.return_to_search_page()

            return result

        except (PlaywrightTimeoutError, Error, RuntimeError) as exc:
            screenshot_path = SCREENSHOT_DIR / f"erro_{gcpj}.png"
            try:
                alvo = detail_page if detail_page else self.page
                alvo.screenshot(path=str(screenshot_path), full_page=True)
            except Exception:
                screenshot_path = Path("")

            if detail_page:
                try:
                    detail_page.close()
                except Exception:
                    pass

            self._update_page_ready = False
            raise RuntimeError(
                f"Falha ao consultar o GCPJ {gcpj}: {exc}. "
                f"Screenshot: {screenshot_path.name if screenshot_path else 'não gerado'}"
            ) from exc