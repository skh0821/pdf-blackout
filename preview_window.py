"""결과 미리보기 창과 선택 대화 상자."""

from __future__ import annotations

import base64
import tkinter as tk
from tkinter import ttk
from typing import Callable

import pymupdf

from theme import DANGER, DESK, PAPER, RULE, draw_page_shadow, hairline

# 파일 하나를 불러오는 함수: (문서 또는 None, 알림 글) 을 돌려준다
Loader = Callable[[], tuple["pymupdf.Document | None", str]]


class PreviewWindow(tk.Toplevel):
    """가린 결과를 쪽마다 넘겨 보는 창.

    items: [(파일 이름, 불러오는 함수), ...]  — 고를 때 처음 한 번만 불러온다.
    saved: True 면 저장된 결과 파일, False 면 저장하지 않은 미리보기.
    """

    def __init__(self, master: tk.Misc, items: list[tuple[str, Loader]], saved: bool,
                 scale: float = 1.0, font_bold=None, start: int = 0) -> None:
        super().__init__(master)
        self.items = items
        self.s = scale
        self.cache: dict[int, tuple[pymupdf.Document | None, str]] = {}
        self.file_idx = 0
        self.page_no = 0
        self._img: tk.PhotoImage | None = None
        self._job: str | None = None

        self.title("결과 미리보기" if not saved else "저장된 결과 보기")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(int(900 * scale), int(sw * 0.9))}x{min(int(1000 * scale), int(sh * 0.9))}")
        self.transient(master)

        self.configure(background=PAPER)
        px = lambda v: int(v * scale)
        # 맨 위 띠: 미리보기(옅은 노랑) / 저장된 결과(옅은 초록). 왼쪽에 진한 색 줄.
        if saved:
            banner_text = ("저장된 결과 파일입니다. 검은 상자는 쪽 내용에 새겨져 옮기거나 지울 수 없습니다.\n"
                           "밖으로 내보내기 전에 쪽마다 넘겨 보며, 가려야 할 곳이 모두 가려졌는지 확인하세요.")
            band_bg, band_line, band_fg = "#E5F3E9", "#1E7E34", "#17552A"
        else:
            banner_text = ("미리보기입니다. 아직 아무 파일도 저장하지 않았습니다.\n"
                           "위치가 맞으면 창을 닫고 '확정하고 새 파일 만들기'를 누르세요.")
            band_bg, band_line, band_fg = "#FFF5D9", "#C98A00", "#5C4300"
        band = tk.Frame(self, bg=band_bg)
        band.pack(side="top", fill="x")
        tk.Frame(band, bg=band_line, width=px(5)).pack(side="left", fill="y")
        tk.Label(band, text=banner_text, bg=band_bg, fg=band_fg, font=font_bold,
                 padx=px(14), pady=px(9), justify="left", anchor="w").pack(side="left", fill="x")

        bar = ttk.Frame(self, padding=(px(14), px(8)))
        bar.pack(side="top", fill="x")
        ttk.Label(bar, text="파일").pack(side="left")
        self.cmb = ttk.Combobox(bar, state="readonly", values=[n for n, _ in items],
                                width=max(20, min(50, max((len(n) for n, _ in items), default=20))))
        self.cmb.pack(side="left", padx=(px(8), px(12)))
        self.cmb.bind("<<ComboboxSelected>>", lambda e: self.show_file(self.cmb.current()))
        self.btn_prev = ttk.Button(bar, text="‹ 이전 쪽", style="Tool.TButton",
                                   command=lambda: self.goto(self.page_no - 1))
        self.btn_prev.pack(side="left")
        self.lbl_page = ttk.Label(bar, text="-", width=10, anchor="center", font=font_bold)
        self.lbl_page.pack(side="left")
        self.btn_next = ttk.Button(bar, text="다음 쪽 ›", style="Tool.TButton",
                                   command=lambda: self.goto(self.page_no + 1))
        self.btn_next.pack(side="left")
        ttk.Button(bar, text="닫기", command=self.close).pack(side="right")

        self.lbl_note = ttk.Label(self, text="", foreground=DANGER, padding=(px(14), 0, px(14), px(6)))
        self.lbl_note.pack(side="top", fill="x")
        hairline(self)

        self.canvas = tk.Canvas(self, background=DESK, highlightthickness=0)
        self.canvas.pack(side="top", fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)

        for key, step in (("<Prior>", -1), ("<Next>", 1), ("<Left>", -1), ("<Right>", 1)):
            self.bind(key, lambda e, st=step: self.goto(self.page_no + st))
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        if items:
            first = start if 0 <= start < len(items) else 0   # 처음 보여 줄 파일(지금 편집 중인 파일)
            self.cmb.current(first)
            self.after(50, lambda: self.show_file(first))
        self.focus_set()

    # -------------------------------------------------------------- 보기
    def _doc(self) -> tuple[pymupdf.Document | None, str]:
        if self.file_idx not in self.cache:
            self.configure(cursor="watch")
            self.update_idletasks()
            try:
                self.cache[self.file_idx] = self.items[self.file_idx][1]()
            except Exception as e:
                self.cache[self.file_idx] = (None, f"불러올 수 없습니다: {e}")
            finally:
                self.configure(cursor="")
        return self.cache[self.file_idx]

    def show_file(self, idx: int) -> None:
        if not (0 <= idx < len(self.items)):
            return
        self.file_idx = idx
        self.page_no = 0
        self.render()

    def goto(self, n: int) -> None:
        doc, _ = self._doc()
        if doc is None:
            return
        n = max(0, min(n, doc.page_count - 1))
        if n != self.page_no:
            self.page_no = n
            self.render()

    def _on_resize(self, _e) -> None:
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(150, self.render)

    def render(self) -> None:
        self.canvas.delete("all")
        doc, note = self._doc()
        self.lbl_note.configure(text=note)
        if doc is None:
            self.lbl_page.configure(text="-")
            self.btn_prev.configure(state="disabled")
            self.btn_next.configure(state="disabled")
            return
        page = doc[self.page_no]
        pad = int(16 * self.s)
        cw = max(self.canvas.winfo_width() - 2 * pad, 100)
        ch = max(self.canvas.winfo_height() - 2 * pad, 100)
        z = min(cw / page.rect.width, ch / page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        self._img = tk.PhotoImage(data=base64.b64encode(pix.tobytes("png")))
        x = (self.canvas.winfo_width() - pix.width) / 2
        draw_page_shadow(self.canvas, x, pad, pix.width, pix.height, self.s)
        self.canvas.create_image(x, pad, anchor="nw", image=self._img)
        self.lbl_page.configure(text=f"{self.page_no + 1} / {doc.page_count} 쪽")
        self.btn_prev.configure(state="normal" if self.page_no > 0 else "disabled")
        self.btn_next.configure(state="normal" if self.page_no < doc.page_count - 1 else "disabled")

    def close(self) -> None:
        for doc, _ in self.cache.values():
            if doc is not None:
                doc.close()
        self.cache.clear()
        self._img = None
        self.destroy()


def ask_choice(master: tk.Misc, title: str, message: str, choices: list[str],
               font_bold=None) -> str | None:
    """버튼 여러 개 중 하나를 고르는 작은 창. 고른 버튼 글씨(닫으면 None)를 돌려준다."""
    win = tk.Toplevel(master)
    win.title(title)
    win.transient(master)
    win.resizable(False, False)
    result: dict[str, str | None] = {"v": None}

    win.configure(background=PAPER)
    s = max(win.winfo_fpixels("1i") / 96.0, 1.0)
    frm = ttk.Frame(win, padding=(int(24 * s), int(20 * s), int(24 * s), int(18 * s)))
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=message, justify="left").pack(anchor="w")
    tk.Frame(frm, height=1, bg=RULE).pack(fill="x", pady=(int(18 * s), int(14 * s)))
    row = ttk.Frame(frm)
    row.pack(anchor="e")

    def pick(v: str) -> None:
        result["v"] = v
        win.destroy()

    for i, c in enumerate(choices):
        # 첫 버튼(가장 많이 고르는 것)은 검은 버튼, 나머지는 흰 버튼
        b = ttk.Button(row, text=c, command=lambda c=c: pick(c),
                       style="Primary.TButton" if i == 0 and len(choices) > 1 else "TButton")
        b.pack(side="left", padx=(int(8 * s) if i else 0, 0))
        if i == 0:
            b.focus_set()
    win.bind("<Escape>", lambda e: win.destroy())
    win.update_idletasks()
    # 부모 창 가운데에 띄우기
    x = master.winfo_rootx() + (master.winfo_width() - win.winfo_width()) // 2
    y = master.winfo_rooty() + (master.winfo_height() - win.winfo_height()) // 3
    win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    win.grab_set()
    master.wait_window(win)
    return result["v"]
