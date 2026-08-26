import os
from pathlib import Path
import shutil
import subprocess
import sys

import wx

from gui.auxWindow import AuxiliaryFrame
from gui.scriptingDocumentation import ScriptingDocumentationDialog, scripting_docs_root
from gui.scriptingPanel import ScriptPanel
from service.scripting.service import ScriptingService


_t = wx.GetTranslation


def open_scripts_folder(parent=None):
    service = ScriptingService.getInstance()
    try:
        os.makedirs(service.directory, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(service.directory)
            return
        if sys.platform == "darwin":
            if shutil.which("open") is None:
                raise OSError("the macOS 'open' command was not found")
            command = ["open", service.directory]
        else:
            desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
            if "kde" in desktop and shutil.which("dolphin") is not None:
                command = ["dolphin", "--new-window", service.directory]
            elif shutil.which("gio") is not None:
                command = ["gio", "open", Path(service.directory).resolve().as_uri()]
            elif shutil.which("xdg-open") is not None:
                command = ["xdg-open", service.directory]
            else:
                raise OSError("no supported desktop folder launcher was found")
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def check():
            return_code = process.poll()
            if return_code not in (None, 0):
                wx.MessageBox(_t("Could not open the scripts folder:\n{} exited with status {}\n\nFolder: {}".format(
                    command[0], return_code, service.directory)), _t("Scripts"),
                    wx.OK | wx.ICON_ERROR, parent)

        wx.CallLater(1000, check)
    except Exception as ex:
        wx.MessageBox(_t("Could not open the scripts folder:\n{}\n\nFolder: {}".format(
            ex, service.directory)), _t("Scripts"), wx.OK | wx.ICON_ERROR, parent)


def open_scripting_documentation(parent=None):
    try:
        landing = scripting_docs_root() / "scripting.md"
        if not landing.is_file():
            raise OSError("documentation entry point was not found: {}".format(landing))
        dialog = ScriptingDocumentationDialog(parent)
        dialog.Show()
    except Exception as ex:
        wx.MessageBox(_t("Could not open the scripting documentation:\n{}".format(ex)),
                      _t("Scripts"), wx.OK | wx.ICON_ERROR, parent)


class ScriptResultWindow(AuxiliaryFrame):
    def __init__(self, parent, manager, session):
        width, height = session.window.initial_size
        super().__init__(parent, title=session.window.title, size=wx.Size(width, height), resizeable=True)
        self.manager = manager
        self.session = session
        self.SetSizeHints(wx.Size(480, 320), wx.DefaultSize)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.panel = ScriptPanel(self, session)
        sizer.Add(self.panel, 1, wx.EXPAND)
        self.SetSizer(sizer)
        self.Bind(wx.EVT_CLOSE, self._closed)
        self.CentreOnParent()

    def _closed(self, event):
        self.manager.window_closed(self)
        event.Skip()


class ScriptWindowManager:
    _instance = None

    @classmethod
    def getInstance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        self.parent = None
        self.windows = {}

    def initialize(self, parent):
        self.parent = parent
        return self

    @property
    def service(self):
        return ScriptingService.getInstance()

    def open_hub(self):
        return ScriptHub.openOne(self.parent, manager=self)

    def refresh_scripts(self):
        self.service.refresh()
        hub = getattr(ScriptHub, "_instance", None)
        if hub:
            hub.rebuild(refresh=False)
        self._refresh_menu()

    def run_script(self, extension_id):
        session = None
        frame = None
        try:
            session = self.service.prepare_run(extension_id)
            frame = ScriptResultWindow(self.parent, self, session)
            old_session = self.service.commit_run(session)
        except (KeyboardInterrupt, SystemExit):
            if frame is not None:
                frame.Destroy()
            if session is not None:
                self.service.discard_run(session)
            raise
        except Exception as ex:
            if frame is not None:
                frame.Destroy()
            if session is not None:
                self.service.discard_run(session)
            self._show_run_error(extension_id, str(ex))
            self.refresh_scripts()
            return None

        old_frame = self.windows.get(extension_id)
        self.windows[extension_id] = frame
        if old_frame is not None:
            old_frame.Close()
        elif old_session is not None:
            self.service.close_run(old_session)
        frame.Show()
        frame.Raise()
        self.refresh_scripts()
        return frame

    def window_closed(self, frame):
        extension_id = frame.session.candidate.id
        if self.windows.get(extension_id) is frame:
            self.windows.pop(extension_id, None)
        self.service.close_run(frame.session)
        self.refresh_scripts()

    def close_all(self):
        for frame in tuple(self.windows.values()):
            frame.Close()

    def _show_run_error(self, extension_id, detail):
        wx.MessageBox(_t("Unable to run script '{}':\n\n{}".format(extension_id, detail)),
                      _t("Script Run Failed"), wx.OK | wx.ICON_ERROR, self.parent)

    def _refresh_menu(self):
        if self.parent is not None and self.parent.GetMenuBar() is not None:
            rebuild = getattr(self.parent.GetMenuBar(), "rebuildRecentScripts", None)
            if rebuild is not None:
                rebuild()


class ScriptHub(AuxiliaryFrame):
    def __init__(self, parent, manager):
        super().__init__(parent, title=_t("Script Hub"), size=wx.Size(900, 620), resizeable=True)
        self.manager = manager
        self.service = manager.service
        self.candidates = []
        self.SetSizeHints(wx.Size(700, 440), wx.DefaultSize)

        main = wx.BoxSizer(wx.VERTICAL)
        warning = wx.StaticText(self, wx.ID_ANY, _t(
            "Security warning: scripts are trusted Python code and run with your account and filesystem privileges."))
        warning.SetForegroundColour(wx.Colour(170, 35, 35))
        warning.SetFont(warning.GetFont().Bold())
        main.Add(warning, 0, wx.EXPAND | wx.ALL, 8)

        self.list = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE)
        for index, (label, width) in enumerate((("Name", 220), ("Version", 90), ("Author", 150),
                                                ("Source", 90), ("Status", 110))):
            self.list.InsertColumn(index, _t(label), width=width)
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._selected)
        self.list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._selected)
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._run)
        main.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_SIMPLE)
        self.details.SetMinSize((-1, 115))
        main.Add(self.details, 0, wx.EXPAND | wx.ALL, 8)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.runButton = wx.Button(self, label=_t("Run"))
        self.errorButton = wx.Button(self, label=_t("Error Details"))
        refresh = wx.Button(self, label=_t("Refresh"))
        folder = wx.Button(self, label=_t("Open Scripts Folder"))
        docs = wx.Button(self, label=_t("Documentation"))
        close = wx.Button(self, wx.ID_CLOSE)
        self.runButton.Bind(wx.EVT_BUTTON, self._run)
        self.errorButton.Bind(wx.EVT_BUTTON, self._show_error)
        refresh.Bind(wx.EVT_BUTTON, lambda _event: self.rebuild(refresh=True))
        folder.Bind(wx.EVT_BUTTON, lambda _event: open_scripts_folder(self))
        docs.Bind(wx.EVT_BUTTON, lambda _event: open_scripting_documentation(self))
        close.Bind(wx.EVT_BUTTON, lambda _event: self.Close())
        for button in (self.runButton, self.errorButton, refresh, folder, docs):
            buttons.Add(button, 0, wx.RIGHT, 5)
        buttons.AddStretchSpacer()
        buttons.Add(close, 0)
        main.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.SetSizer(main)
        self.rebuild(refresh=True)
        self.CentreOnParent()

    def rebuild(self, refresh=False):
        selected_id = self._selected_candidate().id if self._selected_candidate() else None
        if refresh:
            self.service.refresh()
        self.candidates = list(self.service.candidates)
        self.list.DeleteAllItems()
        selected_row = None
        for row, candidate in enumerate(self.candidates):
            metadata = candidate.metadata
            values = (
                metadata.name if metadata is not None else os.path.basename(candidate.path),
                metadata.version if metadata is not None else "—",
                metadata.author if metadata is not None and metadata.author else "—",
                candidate.source_type,
                candidate.status,
            )
            index = self.list.InsertItem(row, values[0] or _t("Invalid script"))
            for column, value in enumerate(values[1:], 1):
                self.list.SetItem(index, column, str(value))
            if candidate.id == selected_id:
                selected_row = index
        if selected_row is not None:
            self.list.Select(selected_row)
        self._selected()
        self.manager._refresh_menu()

    def _selected_candidate(self):
        index = self.list.GetFirstSelected()
        return self.candidates[index] if 0 <= index < len(self.candidates) else None

    def _selected(self, _event=None):
        candidate = self._selected_candidate()
        runnable = candidate is not None and candidate.status in ("available", "running", "run failed")
        self.runButton.Enable(runnable)
        self.errorButton.Enable(candidate is not None and bool(candidate.error or candidate.traceback))
        if candidate is None:
            self.details.SetValue(_t("Select a script to see its details."))
            return
        metadata = candidate.metadata
        lines = []
        if metadata is not None and metadata.description:
            lines.append(metadata.description)
        lines.append("{}: {}".format(_t("Path"), candidate.path))
        if candidate.error:
            lines.append("{}: {}".format(_t("Error"), candidate.error))
        self.details.SetValue("\n".join(lines))

    def _run(self, _event=None):
        candidate = self._selected_candidate()
        if candidate is not None and candidate.id is not None:
            self.manager.run_script(candidate.id)

    def _show_error(self, _event=None):
        candidate = self._selected_candidate()
        if candidate is None or not (candidate.traceback or candidate.error):
            return
        dialog = wx.Dialog(self, title=_t("Script Error Details"), size=wx.Size(850, 520),
                           style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        detail = wx.TextCtrl(dialog, value=candidate.traceback or candidate.error,
                             style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP)
        sizer.Add(detail, 1, wx.EXPAND | wx.ALL, 8)
        close = wx.Button(dialog, wx.ID_CLOSE)
        close.Bind(wx.EVT_BUTTON, lambda _event: dialog.Close())
        sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        dialog.SetSizer(sizer)
        dialog.ShowModal()
        dialog.Destroy()
