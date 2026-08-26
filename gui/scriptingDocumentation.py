import html
import os
import posixpath
from pathlib import Path
from urllib.parse import unquote, urlparse
import webbrowser

import markdown2
import wx
import wx.html

import config


_t = wx.GetTranslation

SCRIPTING_DOCUMENTS = (
    ("scripting.md", "Getting started"),
    ("scripting/ui.md", "UI elements"),
    ("scripting/data.md", "Data and entities"),
    ("scripting/experiments.md", "Experiments"),
    ("scripting/examples.md", "Examples"),
    ("scripting/reference.md", "Stable field catalog"),
)
DOCUMENT_PATHS = frozenset(path for path, _title in SCRIPTING_DOCUMENTS)


def scripting_docs_root():
    return Path(config.pyfaPath or config.getPyfaRoot()) / "docs"


def read_scripting_document(relative_path, root=None):
    if relative_path not in DOCUMENT_PATHS:
        raise ValueError("unknown scripting document '{}'".format(relative_path))
    path = (Path(root) if root is not None else scripting_docs_root()) / relative_path
    return path.read_text(encoding="utf-8")


class ScriptingDocumentationDialog(wx.Dialog):
    def __init__(self, parent, root=None):
        super().__init__(parent, title=_t("Scripting Documentation"), size=(1050, 760),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.root = Path(root) if root is not None else scripting_docs_root()
        self.current_path = SCRIPTING_DOCUMENTS[0][0]
        self.markdown = markdown2.Markdown(extras=("cuddled-lists", "fenced-code-blocks", "tables", "header-ids"))

        main = wx.BoxSizer(wx.VERTICAL)
        content = wx.BoxSizer(wx.HORIZONTAL)
        self.navigation = wx.ListBox(self, choices=[title for _path, title in SCRIPTING_DOCUMENTS])
        self.navigation.SetMinSize((180, -1))
        self.navigation.SetSelection(0)
        self.navigation.Bind(wx.EVT_LISTBOX, self._select_page)
        content.Add(self.navigation, 0, wx.EXPAND | wx.ALL, 6)

        self.browser = wx.html.HtmlWindow(self, style=wx.html.HW_SCROLLBAR_AUTO | wx.BORDER_SIMPLE)
        self.browser.Bind(wx.html.EVT_HTML_LINK_CLICKED, self._open_link)
        content.Add(self.browser, 1, wx.EXPAND | wx.TOP | wx.RIGHT | wx.BOTTOM, 6)
        main.Add(content, 1, wx.EXPAND)

        close = wx.Button(self, wx.ID_CLOSE)
        close.Bind(wx.EVT_BUTTON, lambda _event: self.Close())
        buttons = wx.StdDialogButtonSizer()
        buttons.AddButton(close)
        buttons.Realize()
        main.Add(buttons, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        self.SetSizer(main)
        self._show_page(self.current_path)
        self.CentreOnParent()

    def _select_page(self, _event):
        index = self.navigation.GetSelection()
        if index != wx.NOT_FOUND:
            self._show_page(SCRIPTING_DOCUMENTS[index][0])

    def _show_page(self, relative_path, anchor=None):
        try:
            source = read_scripting_document(relative_path, self.root)
            body = self.markdown.convert(source)
            markup = """
                <html><body bgcolor="#ffffff" text="#202020">
                <font face="sans-serif" size="3">{}</font>
                </body></html>
            """.format(body)
        except Exception as ex:
            markup = "<h2>{}</h2><pre>{}</pre>".format(
                html.escape(_t("Unable to load scripting documentation")), html.escape(str(ex)))
        self.current_path = relative_path
        self.browser.SetPage(markup)
        if anchor:
            self.browser.ScrollToAnchor(anchor)
        for index, (path, _title) in enumerate(SCRIPTING_DOCUMENTS):
            if path == relative_path:
                self.navigation.SetSelection(index)
                break

    def _open_link(self, event):
        href = event.GetLinkInfo().GetHref()
        parsed = urlparse(href)
        if parsed.scheme in ("http", "https", "mailto"):
            webbrowser.open(href)
            return
        if not parsed.path:
            if parsed.fragment:
                self.browser.ScrollToAnchor(parsed.fragment)
            return
        target = posixpath.normpath(posixpath.join(posixpath.dirname(self.current_path), unquote(parsed.path)))
        if target in DOCUMENT_PATHS:
            self._show_page(target, parsed.fragment or None)
            return
        path = (self.root / target).resolve()
        if os.path.commonpath((str(self.root.resolve()), str(path))) == str(self.root.resolve()) and path.exists():
            webbrowser.open(path.as_uri())

