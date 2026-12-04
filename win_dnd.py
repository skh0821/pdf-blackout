"""윈도우 탐색기에서 파일을 창으로 끌어다 놓기(드래그 앤 드롭).

tkinter 에는 파일 끌어다 놓기가 없어서, 윈도우 기본 기능(WM_DROPFILES)을 직접 받는다.
추가 설치가 필요 없다. 윈도우가 아니면 아무 일도 하지 않는다.
"""

from __future__ import annotations

import sys
import tkinter as tk
from typing import Callable

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4

_keep_alive: list = []   # 콜백이 지워지지 않게 붙잡아 둔다


def enable_file_drop(root: tk.Tk, on_drop: Callable[[list[str]], None]) -> bool:
    """root 창에 파일을 끌어다 놓으면 on_drop(경로 목록)을 부른다. 성공하면 True."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32

        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM)

        user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.CallWindowProcW.restype = LRESULT
        user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM]
        shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        shell32.DragQueryFileW.restype = wintypes.UINT
        shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, wintypes.UINT,
                                           wintypes.LPWSTR, wintypes.UINT]
        shell32.DragFinish.argtypes = [ctypes.c_void_p]

        root.update_idletasks()
        hwnd = int(root.wm_frame(), 16)   # 제목 표시줄을 가진 바깥 창

        old_proc = user32.GetWindowLongPtrW(hwnd, GWLP_WNDPROC)

        def wndproc(h, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                try:
                    count = shell32.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)
                    files = []
                    for i in range(count):
                        n = shell32.DragQueryFileW(wparam, i, None, 0)
                        buf = ctypes.create_unicode_buffer(n + 1)
                        shell32.DragQueryFileW(wparam, i, buf, n + 1)
                        files.append(buf.value)
                finally:
                    shell32.DragFinish(wparam)
                # 여기서 tkinter 를 부르면 프로그램이 멈출 수 있다(tkinter 가 일하는 도중이라).
                # 목록에 넣어 두기만 하고, 아래 poll() 이 꺼내서 처리한다.
                pending.append(files)
                return 0
            return user32.CallWindowProcW(old_proc, h, msg, wparam, lparam)

        pending: list[list[str]] = []

        def poll() -> None:
            while pending:
                files = pending.pop(0)
                try:
                    on_drop(files)
                except Exception:
                    root.report_callback_exception(*sys.exc_info())
            root.after(150, poll)

        proc = WNDPROC(wndproc)
        _keep_alive.append(proc)
        user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(proc, ctypes.c_void_p))
        shell32.DragAcceptFiles(hwnd, True)
        root.after(150, poll)
        return True
    except Exception:
        return False
