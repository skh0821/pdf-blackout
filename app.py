"""PDF 가리기 - 화면 프로그램.

1) 기준 PDF를 열어 가릴 곳을 마우스로 끌어 네모를 그린다.
2) 가릴 파일들을 고르면, 모두 같은 자리를 검게 칠하고 그 아래 내용을 실제로 지운다.
원본 파일은 바꾸지 않고, 결과는 따로 저장한다. 인터넷을 쓰지 않는다.
"""

from __future__ import annotations

import base64
import os
import sys
import tkinter as tk
import traceback
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pymupdf

from preview_window import PreviewWindow, ask_choice
from theme import (
    ACCENT, DANGER, DESK, FAINT, INK, MUTED, PAPER, RULE, SOFT,
    apply_theme, bar_label, draw_page_shadow, hairline, key_chip, style_listbox, tint,
)
from win_dnd import enable_file_drop
from blackout_core import (
    MODE_ALL,
    MODE_DRAWN,
    MODE_RANGE,
    Box,
    boxes_for_file,
    Result,
    load_template,
    preview_redacted,
    redact_pdf,
    save_template,
    unique_output_path,
)

APP_TITLE = "PDF 가리기"
MIN_DRAG = 4          # 이보다 작게 끌면 상자로 치지 않음(화면 픽셀)
ZOOM_STEPS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)

# 상자 색: 어디까지 가리는지 한눈에 보이게
COLOR_PAGE = "#1fa34a"   # 초록: 이 파일 · 일부 쪽 (그냥 끌기)
COLOR_FILE = "#8e44ad"   # 보라: 이 파일 · 모든 쪽 (Ctrl+끌기)
COLOR_ALL = "#e02020"    # 빨강: 모든 파일 (Ctrl+Shift+끌기)


KIND_BUTTONS = (                       # (종류, 버튼 글씨, 색)
    ("page", "이 쪽만", COLOR_PAGE),
    ("file", "이 파일 모든 쪽", COLOR_FILE),
    ("all", "모든 파일", COLOR_ALL),
)
KIND_TEXT = {"page": "#17803a", "file": COLOR_FILE, "all": "#c0392b"}   # 흰 바탕 위 글씨용
RANGE_HINT = "예: 2-5, 8, 10-   (10- 는 10쪽부터 끝까지)"


def box_kind(b: Box) -> str:
    """상자 종류: all(모든 파일) / file(이 파일 모든 쪽) / page(이 파일 일부 쪽)."""
    if b.is_common:
        return "all"
    if b.page_mode == MODE_ALL:
        return "file"
    return "page"


def box_color(b: Box, text: bool = False) -> str:
    """상자 테두리 색. text=True 면 목록 글씨용(조금 진하게)."""
    if b.is_common:
        return "#c0392b" if text else COLOR_ALL
    if b.page_mode == MODE_ALL:
        return COLOR_FILE
    return "#17803a" if text else COLOR_PAGE


def enable_dpi_awareness() -> None:
    """윈도우 화면 배율에서 글자가 흐리게 보이지 않게 한다."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title(APP_TITLE)
        # 화면 배율(125%, 150% 등)에 맞춰 크기를 키운다
        self.s = max(root.winfo_fpixels("1i") / 96.0, 1.0)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(int(1280 * self.s), int(sw * 0.95)), min(int(860 * self.s), int(sh * 0.9))
        root.geometry(f"{w}x{h}")
        root.minsize(min(int(900 * self.s), sw), min(int(600 * self.s), sh))
        if sys.platform == "win32":
            try:
                root.state("zoomed")   # 처음부터 창을 최대화
            except tk.TclError:
                pass
        self._wrap = int(330 * self.s)

        self.f = apply_theme(root, self.s)     # 색·글꼴·버튼 모양 (theme.py)
        self.font_bold = self.f.bold
        self.font_big = self.f.big
        self._origin = (0.0, 0.0)              # 화면에서 종이 왼쪽 위 자리

        # 상태
        self.doc: pymupdf.Document | None = None
        self.ref_path: Path | None = None
        self.ref_aspect: float | None = None
        self.page_no = 0
        self.zoom: float | None = None       # None = 폭 맞춤
        self.boxes: list[Box] = []
        self.targets: list[Path] = []
        self.out_dir: Path | None = None
        self.range_text = tk.StringVar(value="")

        self._img: tk.PhotoImage | None = None
        self._img_size = (1, 1)
        self._drag: dict | None = None            # 지금 끌고 있는 동작(새로 그리기/옮기기/크기)
        self._history: list[list[Box]] = []       # 되돌리기용
        self._list_map: list[int] = []            # 상자 목록 줄 → self.boxes 번호
        self._resize_job: str | None = None

        self._build_ui()
        self._bind_keys()
        self._refresh_all()

    # ------------------------------------------------------------------ 화면 구성
    def _px(self, v: float) -> int:
        return int(v * self.s)

    def _vrule(self, parent: tk.Misc) -> None:
        """도구 막대 안의 세로 가는 선."""
        tk.Frame(parent, width=1, bg=RULE).pack(side="left", fill="y", padx=self._px(10), pady=self._px(5))

    def _build_ui(self) -> None:
        px, f = self._px, self.f

        # 위쪽 도구 막대: 이름표 + 열기 + 쪽 넘기기 + 확대
        bar = ttk.Frame(self.root, padding=(px(16), px(9), px(16), px(9)))
        bar.pack(side="top", fill="x")
        mark = tk.Frame(bar, bg=PAPER)
        mark.pack(side="left", padx=(0, px(20)))
        tk.Label(mark, text="PDF", bg=PAPER, fg=INK, font=f.title, bd=0).pack(side="left", padx=(0, px(5)))
        bar_label(mark, "가리기", f.title, padx=px(7)).pack(side="left")
        ttk.Button(bar, text="PDF 열기", command=self.open_reference).pack(side="left")
        ttk.Button(bar, text="위치 불러오기", style="Tool.TButton",
                   command=self.load_positions).pack(side="left", padx=(px(6), 0))
        ttk.Button(bar, text="위치 저장", style="Tool.TButton",
                   command=self.save_positions).pack(side="left")
        self._vrule(bar)
        self.btn_prev = ttk.Button(bar, text="‹ 이전 쪽", style="Tool.TButton",
                                   command=lambda: self.goto_page(self.page_no - 1))
        self.btn_prev.pack(side="left")
        self.lbl_page = ttk.Label(bar, text="-", width=10, anchor="center", font=f.bold)
        self.lbl_page.pack(side="left")
        self.btn_next = ttk.Button(bar, text="다음 쪽 ›", style="Tool.TButton",
                                   command=lambda: self.goto_page(self.page_no + 1))
        self.btn_next.pack(side="left")
        self._vrule(bar)
        ttk.Button(bar, text="−", width=2, style="Tool.TButton",
                   command=lambda: self.change_zoom(-1)).pack(side="left")
        self.lbl_zoom = ttk.Label(bar, text="-", width=5, anchor="center", foreground=MUTED)
        self.lbl_zoom.pack(side="left")
        ttk.Button(bar, text="+", width=2, style="Tool.TButton",
                   command=lambda: self.change_zoom(+1)).pack(side="left")
        ttk.Button(bar, text="한 쪽 전체 보기", style="Tool.TButton",
                   command=self.fit_width).pack(side="left", padx=(px(4), 0))
        self.lbl_file = ttk.Label(bar, text="", foreground=MUTED)
        self.lbl_file.pack(side="right")
        hairline(self.root)

        # 아래 상태 줄 (먼저 붙여 두어야 창이 작아져도 안 잘린다)
        self.status = ttk.Label(self.root, text="", style="Status.TLabel", anchor="w")
        self.status.pack(side="bottom", fill="x")
        hairline(self.root, side="bottom")

        body = tk.Frame(self.root, bg=PAPER)
        body.pack(side="top", fill="both", expand=True)

        # 오른쪽 작업 칸: 아래 확정 버튼은 고정, 위쪽 내용은 화면이 작으면 굴려 본다
        side_wrap = tk.Frame(body, bg=PAPER, width=px(388))
        side_wrap.pack(side="right", fill="y")
        side_wrap.pack_propagate(False)
        tk.Frame(body, width=1, bg=RULE).pack(side="right", fill="y")
        foot = ttk.Frame(side_wrap, padding=(px(20), 0, px(20), px(18)))
        foot.pack(side="bottom", fill="x")
        self._side_canvas = tk.Canvas(side_wrap, bg=PAPER, highlightthickness=0, bd=0,
                                      yscrollincrement=px(24))
        self._side_sb = ttk.Scrollbar(side_wrap, orient="vertical", command=self._side_canvas.yview)
        self._side_canvas.configure(yscrollcommand=self._side_sb.set)
        self._side_canvas.pack(side="left", fill="both", expand=True)
        side = ttk.Frame(self._side_canvas, padding=(px(20), px(14), px(20), px(2)))
        self._side_inner = side
        self._side_win = self._side_canvas.create_window(0, 0, window=side, anchor="nw")
        side.bind("<Configure>", self._fit_side)
        self._side_canvas.bind("<Configure>", self._fit_side)
        self.root.bind_all("<MouseWheel>", self._on_side_wheel, add="+")
        self._build_side(side, foot)

        # 왼쪽 PDF 보기 칸 (옅은 회색 책상 위에 종이)
        view = tk.Frame(body, bg=DESK)
        view.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(view, background=DESK, highlightthickness=0, cursor="crosshair")
        vs = ttk.Scrollbar(view, orient="vertical", command=self.canvas.yview,
                           style="Desk.Vertical.TScrollbar")
        hs = ttk.Scrollbar(view, orient="horizontal", command=self.canvas.xview,
                           style="Desk.Horizontal.TScrollbar")
        self.canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", self.on_right_click)
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.configure(takefocus=1)
        for key, (dx, dy) in {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.items():
            self.canvas.bind(f"<{key}>", lambda e, dx=dx, dy=dy: self.nudge(dx, dy))
            self.canvas.bind(f"<Shift-{key}>", lambda e, dx=dx, dy=dy: self.nudge(dx * 10, dy * 10))
        self.canvas.bind("<Delete>", lambda e: self.delete_selected_box())
        self.canvas.bind("<Escape>", lambda e: (self._select(None), self._draw_boxes()))
        self.canvas.bind("<Configure>", self.on_canvas_resize)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Control-MouseWheel>", self.on_ctrl_wheel)

    def _fit_side(self, _e=None) -> None:
        """작업 칸 내용이 넘치면 굴림 막대를 보이고, 남으면 '가릴 파일' 목록을 늘린다."""
        c = self._side_canvas
        need, have = self._side_inner.winfo_reqheight(), c.winfo_height()
        height = max(need, have)
        c.itemconfigure(self._side_win, width=c.winfo_width(), height=height)
        c.configure(scrollregion=(0, 0, c.winfo_width(), height))
        if need > have + 1:
            if not self._side_sb.winfo_ismapped():
                self._side_sb.pack(side="right", fill="y", before=c)
        elif self._side_sb.winfo_ismapped():
            self._side_sb.pack_forget()
            c.yview_moveto(0)

    def _on_side_wheel(self, e) -> None:
        """작업 칸 위에서 마우스 휠 → 작업 칸을 굴린다(목록 안에서는 목록만)."""
        w = e.widget
        if isinstance(w, tk.Listbox) or not str(w).startswith(str(self._side_canvas)):
            return
        if self._side_sb.winfo_ismapped():
            self._side_canvas.yview_scroll(int(-e.delta / 120) * 2, "units")

    def _step(self, parent: tk.Misc, num: str, title: str) -> None:
        """단계 제목: 검은 막대 번호 + 제목."""
        row = tk.Frame(parent, bg=PAPER)
        row.pack(fill="x")
        bar_label(row, num, self.f.bold, padx=self._px(6)).pack(side="left")
        ttk.Label(row, text=title, style="Head.TLabel").pack(side="left", padx=(self._px(9), 0))

    def _muted(self, parent: tk.Misc, text: str, **pack) -> ttk.Label:
        lbl = ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=self._wrap, justify="left")
        lbl.pack(anchor="w", **pack)
        return lbl

    def _build_side(self, side: ttk.Frame, foot: ttk.Frame) -> None:
        px, f = self._px, self.f

        # 맨 아래(고정): 3. 저장 폴더 + 미리보기 + 확정(검은 막대)
        hairline(foot, pady=(0, px(10)))
        head = tk.Frame(foot, bg=PAPER)
        head.pack(fill="x")
        bar_label(head, "3", f.bold, padx=px(6)).pack(side="left")
        ttk.Label(head, text="결과 저장 폴더", style="Head.TLabel").pack(side="left", padx=(px(9), 0))
        ttk.Button(head, text="바꾸기", style="Tool.TButton", command=self.choose_out_dir).pack(side="right")
        self.lbl_out = ttk.Label(foot, text="-", style="Muted.TLabel", wraplength=self._wrap, justify="left")
        self.lbl_out.pack(anchor="w", pady=(px(2), px(10)))
        ttk.Button(foot, text="결과 미리보기 (저장 안 함)", command=self.preview).pack(fill="x")
        self.btn_run = ttk.Button(foot, text="확정하고 새 파일 만들기", style="Bar.TButton",
                                  command=self.run)
        self.btn_run.pack(fill="x", pady=(px(8), 0))

        # 1. 가릴 곳 그리기
        self._step(side, "1", "가릴 곳 그리기")
        legend = tk.Frame(side, bg=PAPER)
        legend.pack(fill="x", pady=(px(8), px(3)))
        legend.grid_columnconfigure(1, minsize=px(132))
        rows = ((("끌기",), "이 쪽만", COLOR_PAGE),
                (("Ctrl", "끌기"), "이 파일 모든 쪽", COLOR_FILE),
                (("Ctrl", "Shift", "끌기"), "모든 파일 모든 쪽", COLOR_ALL))
        for r, (keys, words, color) in enumerate(rows):
            sw = tk.Canvas(legend, width=px(20), height=px(13), bg=PAPER, highlightthickness=0, bd=0)
            sw.create_rectangle(px(2), px(2), px(19), px(12), outline=color, width=max(2, px(2)),
                                fill="black", stipple="gray50")
            sw.grid(row=r, column=0, sticky="w", pady=px(2))
            kf = tk.Frame(legend, bg=PAPER)
            kf.grid(row=r, column=1, sticky="w", padx=(px(8), 0))
            for i, k in enumerate(keys):
                if i:
                    tk.Label(kf, text="+", bg=PAPER, fg=MUTED, font=f.small, bd=0).pack(side="left", padx=px(3))
                if k == "끌기":
                    tk.Label(kf, text="끌기", bg=PAPER, fg=INK, font=f.body, bd=0).pack(side="left")
                else:
                    key_chip(kf, k, f).pack(side="left")
            tk.Label(legend, text=words, bg=PAPER, fg=INK, font=f.body, bd=0).grid(row=r, column=2, sticky="w")
        self._muted(side, "상자를 끌어 옮기고 파란 점으로 크기를 고칩니다. "
                          "Delete로 지우고 Ctrl+Z로 되돌립니다.",
                    pady=(px(2), px(8)))

        lf = ttk.Frame(side)
        lf.pack(fill="x")
        self.lst_boxes = tk.Listbox(lf, height=3, exportselection=False, selectmode="extended")
        style_listbox(self.lst_boxes, f)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.lst_boxes.yview)
        self.lst_boxes.configure(yscrollcommand=sb.set)
        self.lst_boxes.pack(side="left", fill="x", expand=True)
        sb.pack(side="right", fill="y")
        self.lst_boxes.bind("<<ListboxSelect>>", self.on_box_select)
        self.lst_boxes.bind("<Delete>", lambda e: self.delete_selected_box())
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(px(6), 0))
        ttk.Button(row, text="고른 상자 지우기", command=self.delete_selected_box).pack(side="left")
        ttk.Button(row, text="상자 모두 지우기", command=self.clear_boxes).pack(side="left", padx=px(6))

        # 고른 상자의 종류 바꾸기 — 버튼 3개 (그리기 방법과 같은 색·같은 뜻)
        self.lbl_kind_head = ttk.Label(side, text="", style="Sub.TLabel")
        self.lbl_kind_head.pack(anchor="w", pady=(px(10), px(4)))
        row = tk.Frame(side, bg=PAPER)
        row.pack(fill="x")
        self.kind_buttons: dict[str, tk.Button] = {}
        self._kind_frames: dict[str, tk.Frame] = {}
        for i, (kind, label, color) in enumerate(KIND_BUTTONS):
            row.grid_columnconfigure(i, weight=1, uniform="kind")
            fr = tk.Frame(row, bg=color, bd=0)
            fr.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(6), 0))
            b = tk.Button(fr, text=label, relief="flat", bd=0, font=f.medium, cursor="hand2",
                          padx=px(2), pady=px(5), command=lambda k=kind: self.set_kind(k))
            b.pack(fill="both", expand=True, padx=1, pady=1)
            self.kind_buttons[kind] = b
            self._kind_frames[kind] = fr
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(px(8), 0))
        ttk.Label(row, text="쪽 범위").pack(side="left")
        self.ent_range = ttk.Entry(row, textvariable=self.range_text, width=14, font=f.body)
        self.ent_range.pack(side="left", fill="x", expand=True, padx=(px(8), px(6)))
        self.ent_range.bind("<Return>", lambda e: self.apply_range())
        self.btn_range = ttk.Button(row, text="적용", command=self.apply_range)
        self.btn_range.pack(side="left")
        self.lbl_range_hint = self._muted(side, RANGE_HINT, pady=(px(3), 0))
        self._scope_widgets = [self.ent_range, self.btn_range]

        hairline(side, pady=px(11))

        # 2. 가릴 파일
        self._step(side, "2", "가릴 파일")
        lf = ttk.Frame(side)
        lf.pack(fill="both", expand=True, pady=(px(8), 0))
        self.lst_targets = tk.Listbox(lf, height=2, selectmode="extended")
        style_listbox(self.lst_targets, f)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.lst_targets.yview)
        self.lst_targets.configure(yscrollcommand=sb.set)
        self.lst_targets.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.lst_targets.bind("<Delete>", lambda e: self.remove_targets())
        self.lst_targets.bind("<Double-Button-1>", self.on_target_open)
        self.lst_targets.bind("<Return>", self.on_target_open)
        self._muted(side, "파일을 두 번 누르면 화면에 엽니다.", pady=(px(4), 0))
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(px(8), 0))
        ttk.Button(row, text="파일 추가", command=self.add_target_files).pack(side="left")
        ttk.Button(row, text="폴더째 추가", command=self.add_target_folder).pack(side="left", padx=px(6))
        ttk.Button(row, text="목록에서 빼기", command=self.remove_targets).pack(side="left")
        tk.Frame(side, height=px(8), bg=PAPER).pack(fill="x")

    def _bind_keys(self) -> None:
        self.root.bind("<Control-z>", lambda e: self.undo_box())
        self.root.bind("<Control-o>", lambda e: self.open_reference())
        self.root.bind("<Prior>", lambda e: self.goto_page(self.page_no - 1))   # PageUp
        self.root.bind("<Next>", lambda e: self.goto_page(self.page_no + 1))    # PageDown

    # ------------------------------------------------------------------ 기준 PDF
    def open_reference(self) -> None:
        path = filedialog.askopenfilename(
            title="PDF 열기 (화면에 열고 가릴 파일 목록에도 넣습니다)",
            filetypes=[("PDF 파일", "*.pdf"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        self.load_reference(Path(path))

    def load_reference(self, path: Path) -> None:
        try:
            doc = pymupdf.open(path)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"파일을 열 수 없습니다.\n{e}")
            return
        if doc.needs_pass:
            doc.close()
            messagebox.showerror(APP_TITLE, "비밀번호가 걸린 PDF는 열 수 없습니다.")
            return
        if not doc.is_pdf or doc.page_count == 0:
            doc.close()
            messagebox.showerror(APP_TITLE, "PDF 파일이 아니거나 빈 파일입니다.")
            return
        if self.doc:
            self.doc.close()
        path = path.resolve()
        self.doc = doc
        self.ref_path = path
        self.page_no = 0
        first = doc[0].rect
        self.ref_aspect = first.width / first.height
        # 연 파일은 가릴 파일 목록에 더한다. 이미 있던 파일은 그대로 둔다(빼지 않음).
        if path not in self.targets:
            self.targets.append(path)
        if self.out_dir is None:
            self.out_dir = path.parent / "가림결과"
        self._refresh_all()
        n = len(self.targets)
        extra = f" (가릴 파일 {n}개 — 새로 그린 상자는 이 파일에만 쓰입니다)" if n > 1 else ""
        self._set_status(f"'{path.name}' 을(를) 화면에 열었습니다.{extra}")

    def on_target_open(self, _e=None) -> None:
        """가릴 파일 목록에서 두 번 누른 파일을 화면에 연다(상자는 그대로)."""
        sel = self.lst_targets.curselection()
        if sel and self.targets[sel[0]] != self.ref_path:
            self.load_reference(self.targets[sel[0]])

    def on_files_dropped(self, paths: list[str]) -> None:
        """탐색기에서 창으로 끌어다 놓은 파일 처리.

        PDF 하나 → 바로 열어 가릴 곳을 그릴 수 있게 한다.
        여러 개·폴더 → 가릴 파일 목록에 넣는다(아직 연 PDF가 없으면 첫 파일을 연다).
        """
        out = self.out_dir.resolve() if self.out_dir else None
        pdfs: list[Path] = []
        had_folder = False
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                had_folder = True
                pdfs += sorted(q for q in p.iterdir()
                               if q.is_file() and q.suffix.lower() == ".pdf" and q.parent.resolve() != out)
            elif p.is_file() and p.suffix.lower() == ".pdf":
                pdfs.append(p)
        self.root.lift()
        self.root.focus_force()
        if not pdfs:
            messagebox.showinfo(APP_TITLE, "PDF 파일(또는 PDF가 든 폴더)만 넣을 수 있습니다.")
            return
        if len(pdfs) == 1 and not had_folder:
            self.load_reference(pdfs[0])
            return
        if self.doc is None:
            self.load_reference(pdfs[0])
        self._add_targets(pdfs)

    def goto_page(self, n: int) -> None:
        if not self.doc:
            return
        n = max(0, min(n, self.doc.page_count - 1))
        if n != self.page_no:
            self.page_no = n
            self._refresh_all()

    # ------------------------------------------------------------------ 확대
    def _current_zoom(self) -> float:
        if not self.doc:
            return 1.0
        if self.zoom is not None:
            return self.zoom
        # 기본: 한 쪽 전체가 화면에 다 보이게
        width = max(self.canvas.winfo_width() - 2 * self.PAD, 200)
        height = max(self.canvas.winfo_height() - 2 * self.PAD, 200)
        r = self.doc[self.page_no].rect
        return min(width / r.width, height / r.height)

    def change_zoom(self, step: int) -> None:
        if not self.doc:
            return
        cur = self._current_zoom()
        if step > 0:
            bigger = [z for z in ZOOM_STEPS if z > cur + 1e-3]
            self.zoom = bigger[0] if bigger else ZOOM_STEPS[-1]
        else:
            smaller = [z for z in ZOOM_STEPS if z < cur - 1e-3]
            self.zoom = smaller[-1] if smaller else ZOOM_STEPS[0]
        self._render_page()

    def fit_width(self) -> None:
        self.zoom = None
        self._render_page()

    def on_canvas_resize(self, _e) -> None:
        if self.zoom is None or not self.doc:    # 쪽 맞춤 중이거나 빈 화면 안내면 다시 그림
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(150, self._render_page)

    def on_wheel(self, e) -> None:
        self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units")

    def on_ctrl_wheel(self, e) -> None:
        self.change_zoom(1 if e.delta > 0 else -1)

    # ------------------------------------------------------------------ 그리기
    @property
    def PAD(self) -> int:  # 페이지 그림 둘레 여백(화면 픽셀)
        return int(20 * self.s)

    def _render_page(self) -> None:
        self.canvas.delete("all")
        if not self.doc:
            self.canvas.configure(scrollregion=(0, 0, 0, 0))
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            self.lbl_zoom.configure(text="")
            self._draw_empty()
            return
        z = self._current_zoom()
        page = self.doc[self.page_no]
        # 화면에 보여 주기 위해 페이지를 그림으로만 그린다(글자 분석은 하지 않음)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        self._img = tk.PhotoImage(data=base64.b64encode(pix.tobytes("png")))
        self._img_size = (pix.width, pix.height)
        p = self.PAD
        # 종이는 가로 가운데에 둔다(화면보다 크면 왼쪽 여백부터)
        ox = max(p, (self.canvas.winfo_width() - pix.width) // 2)
        self._origin = (ox, p)
        draw_page_shadow(self.canvas, ox, p, pix.width, pix.height, self.s)
        self.canvas.create_image(ox, p, anchor="nw", image=self._img, tags="page")
        self.canvas.configure(scrollregion=(0, 0, max(pix.width + 2 * p, ox * 2 + pix.width),
                                            pix.height + 2 * p))
        self.lbl_zoom.configure(text=f"{round(z * 100)}%")
        self._draw_boxes()

    def _draw_empty(self) -> None:
        """PDF를 열기 전: 끌어다 놓을 자리와 작은 종이 그림."""
        c, s, f = self.canvas, self.s, self.f
        cw, ch = max(c.winfo_width(), 300), max(c.winfo_height(), 300)
        bw = min(int(540 * s), cw - int(48 * s))
        bh = int(300 * s)
        x0 = (cw - bw) / 2
        y0 = max((ch - bh) / 2 - 24 * s, 16 * s)
        c.create_rectangle(x0, y0, x0 + bw, y0 + bh, outline="#AEB6C0", dash=(6, 5), width=max(1, int(s)))
        # 작은 종이: 글 줄 몇 개와 그중 하나를 덮은 검은 가림 막대
        pw, ph = 58 * s, 76 * s
        px0, py0 = cw / 2 - pw / 2, y0 + 34 * s
        draw_page_shadow(c, px0, py0, pw, ph, s)
        c.create_rectangle(px0, py0, px0 + pw, py0 + ph, fill=PAPER, outline="")
        for i, frac in enumerate((0.75, 0.55, 0.85, 0.8, 0.6, 0.7)):
            ly = py0 + (14 + i * 9.5) * s
            x_end = px0 + 9 * s + (pw - 18 * s) * frac
            if i == 1:
                c.create_rectangle(px0 + 8 * s, ly - 3.5 * s, px0 + pw - 8 * s, ly + 3.5 * s,
                                   fill="black", outline="")
            else:
                c.create_line(px0 + 9 * s, ly, x_end, ly, fill="#CDD3DA", width=max(2, int(2.5 * s)))
        ty = py0 + ph + 30 * s
        c.create_text(cw / 2, ty, text="PDF를 여기에 끌어다 놓으세요", font=f.title, fill=INK)
        c.create_text(cw / 2, ty + 26 * s, justify="center", font=f.body, fill=MUTED, anchor="n",
                      text="또는 위쪽 'PDF 열기'를 누르세요.\n"
                           "여러 파일이나 폴더를 놓으면 '가릴 파일' 목록에 들어갑니다.")
        c.create_text(cw / 2, y0 + bh + 20 * s, justify="center", font=f.small, fill=MUTED, anchor="n",
                      text="저장해 둔 위치가 있으면 위쪽 '위치 불러오기'로 PDF를 열지 않고 바로 가릴 수 있습니다.")

    def _draw_boxes(self) -> None:
        self.canvas.delete("box")
        self.canvas.delete("handle")
        self.canvas.delete("scopenote")
        if not self.doc:
            return
        w, h = self._img_size
        ox, oy = self._origin
        sel = self._sel()                 # 하나만 골랐을 때(크기 조절 점 표시용)
        chosen = set(self._sels())        # 여러 개 고른 경우 모두 파란 테두리
        for idx, b in enumerate(self.boxes):
            if not self._visible(idx):
                continue
            selected = idx in chosen
            coords = self._box_coords(b)
            color = box_color(b)
            if b.applies_to_page(self.page_no):
                self.canvas.create_rectangle(
                    *coords, fill="black", stipple="gray50",
                    outline=ACCENT if selected else color, width=3 if selected else 2,
                    tags=("box", f"box{idx}"),
                )
            else:
                # 이 쪽은 가리지 않는 상자(쪽 범위 밖 등) → 점선으로만
                self.canvas.create_rectangle(
                    *coords, outline=ACCENT if selected else MUTED, width=2, dash=(6, 4),
                    tags=("box", f"box{idx}"),
                )
        # 고른 상자에는 크기 조절 점(8개)을 보여 준다
        if sel is not None and self._visible(sel):
            hs = self.HANDLE
            for _name, (hx, hy) in self._handle_points(self.boxes[sel]).items():
                self.canvas.create_rectangle(hx - hs, hy - hs, hx + hs, hy + hs,
                                             fill="white", outline=ACCENT, width=2, tags="handle")
            b = self.boxes[sel]
            if not b.applies_to_page(self.page_no):
                msg = ("고른 상자의 쪽 범위를 바르게 적어 주세요" if b.range_error()
                       else f"고른 상자는 이 쪽({self.page_no + 1}쪽)을 가리지 않습니다")
                t = self.canvas.create_text(ox + w / 2, oy + 14 * self.s, text=msg, anchor="n",
                                            fill="white", font=self.font_bold, tags="scopenote")
                x0, y0, x1, y1 = self.canvas.bbox(t)
                bg = self.canvas.create_rectangle(x0 - 12, y0 - 6, x1 + 12, y1 + 6,
                                                  fill=DANGER, outline="", tags="scopenote")
                self.canvas.tag_lower(bg, t)

    # ------------------------------------------------------------------ 고른 상자 종류 바꾸기
    # 버튼 3개: 이 쪽만(초록) / 이 파일 모든 쪽(보라) / 모든 파일(빨강) — 그리기 방법과 같은 뜻.
    # 여러 상자를 골라 두면 한꺼번에 바뀐다. 아무것도 안 골랐으면 버튼이 잠긴다.
    def _sync_scope_ui(self) -> None:
        """고른 상자의 종류를 버튼에 보여 준다(지금 종류의 버튼은 눌린 모양)."""
        sels = self._sels()
        if sels:
            kinds = {box_kind(self.boxes[i]) for i in sels}
            if len(sels) == 1:
                row = self._list_map.index(sels[0]) + 1 if sels[0] in self._list_map else "?"
                self.lbl_kind_head.configure(text=f"고른 상자 {row}의 종류 바꾸기", foreground=INK)
            else:
                self.lbl_kind_head.configure(text=f"고른 상자 {len(sels)}개의 종류 바꾸기", foreground=INK)
            for kind, _label, _color in KIND_BUTTONS:
                self._paint_kind(kind, "on" if kinds == {kind} else "off")
            for w in self._scope_widgets:
                w.configure(state="normal")
            # 상자 하나가 쪽 범위 상자면 그 범위를 칸에 보여 준다
            b = self.boxes[sels[0]]
            if len(sels) == 1 and b.page_mode == MODE_RANGE:
                self.range_text.set(b.page_range)
        else:
            self.lbl_kind_head.configure(text="목록에서 상자를 고르세요 (여러 개는 Ctrl+클릭)",
                                         foreground=MUTED)
            for kind, _label, _color in KIND_BUTTONS:
                self._paint_kind(kind, "disabled")
            for w in self._scope_widgets:
                w.configure(state="disabled")
        self.lbl_range_hint.configure(text=RANGE_HINT, foreground=MUTED)

    def _paint_kind(self, kind: str, mode: str) -> None:
        """종류 버튼 모양. on = 지금 종류(색을 채움), off = 바꿀 수 있음(색 테두리), disabled = 잠김."""
        label, color = {k: (lb, c) for k, lb, c in KIND_BUTTONS}[kind]
        b, fr = self.kind_buttons[kind], self._kind_frames[kind]
        if mode == "on":
            fr.configure(bg=color)
            b.configure(state="normal", bg=color, fg=PAPER, activebackground=color,
                        activeforeground=PAPER, relief="sunken", text="✓ " + label, cursor="hand2")
        elif mode == "off":
            text_color = KIND_TEXT[kind]
            fr.configure(bg=color)
            b.configure(state="normal", bg=PAPER, fg=text_color, activebackground=tint(color, 0.86),
                        activeforeground=text_color, relief="flat", text=label, cursor="hand2")
        else:
            fr.configure(bg=RULE)
            b.configure(state="disabled", bg=SOFT, disabledforeground=FAINT, relief="flat",
                        text=label, cursor="")

    def set_kind(self, kind: str) -> None:
        """고른 상자(들)를 이 쪽만 / 이 파일 모든 쪽 / 모든 파일 로 바꾼다."""
        sels = self._sels()
        if not sels:
            return
        if kind != "all" and self.ref_path is None:
            messagebox.showinfo(APP_TITLE, "PDF를 먼저 열어 주세요.")
            return
        cur = str(self.ref_path)
        had_common = any(self.boxes[i].is_common for i in sels)
        self._push_history()
        for i in sels:
            b = self.boxes[i]
            if kind == "page":      # 이 파일 · 지금 보는 쪽만
                self.boxes[i] = replace(b, file=cur, page=self.page_no, page_mode=MODE_DRAWN, page_range="")
            elif kind == "file":    # 이 파일 · 모든 쪽
                self.boxes[i] = replace(b, file=cur, page_mode=MODE_ALL, page_range="")
            else:                   # 모든 파일 · 모든 쪽
                self.boxes[i] = replace(b, file=None, page_mode=MODE_ALL, page_range="")
        self._refresh_box_list(select=sels)
        self._draw_boxes()
        words = {"page": f"이 파일 · {self.page_no + 1}쪽만", "file": "이 파일 · 모든 쪽",
                 "all": "모든 파일 · 모든 쪽"}[kind]
        msg = f"상자 {len(sels)}개를 '{words}' 로 바꿨습니다."
        if had_common and kind != "all":
            msg += " (다른 파일에서는 빠졌습니다. Ctrl+Z로 되돌릴 수 있습니다)"
        self._set_status(msg)

    def apply_range(self) -> None:
        """고른 상자(들)를 적은 쪽 범위에만 가리게 한다(파일은 그대로)."""
        sels = self._sels()
        if not sels:
            return
        rng = self.range_text.get()
        err = Box(0, 0, 0, 0, 0, page_mode=MODE_RANGE, page_range=rng).range_error()
        if err:
            self.lbl_range_hint.configure(text=err, foreground=DANGER)
            self.ent_range.focus_set()
            return
        self._push_history()
        for i in sels:
            self.boxes[i] = replace(self.boxes[i], page_mode=MODE_RANGE, page_range=rng.strip())
        self._refresh_box_list(select=sels)
        self._draw_boxes()
        self._set_status(f"상자 {len(sels)}개를 {rng.strip()}쪽에만 가리도록 바꿨습니다.")

    # ------------------------------------------------------------------ 상자 좌표 도우미
    @property
    def HANDLE(self) -> int:  # 크기 조절 점의 반지름(화면 픽셀)
        return max(4, int(5 * self.s))

    def _to_fraction(self, cx: float, cy: float) -> tuple[float, float]:
        w, h = self._img_size
        ox, oy = self._origin
        fx = (cx - ox) / w
        fy = (cy - oy) / h
        return min(max(fx, 0.0), 1.0), min(max(fy, 0.0), 1.0)

    def _box_coords(self, b: Box) -> tuple[float, float, float, float]:
        w, h = self._img_size
        ox, oy = self._origin
        return ox + b.x0 * w, oy + b.y0 * h, ox + b.x1 * w, oy + b.y1 * h

    def _handle_points(self, b: Box) -> dict[str, tuple[float, float]]:
        x0, y0, x1, y1 = self._box_coords(b)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        return {"nw": (x0, y0), "n": (mx, y0), "ne": (x1, y0), "e": (x1, my),
                "se": (x1, y1), "s": (mx, y1), "sw": (x0, y1), "w": (x0, my)}

    def _visible(self, idx: int) -> bool:
        """지금 보는 파일·쪽에 이 상자가 보이는가."""
        if not self.doc or not (0 <= idx < len(self.boxes)):
            return False
        b = self.boxes[idx]
        if not b.belongs_to(self.ref_path):
            return False
        # 이 쪽을 가리는 상자 + (가리지 않더라도) 이 쪽에 그린 상자는 보인다(점선)
        return b.applies_to_page(self.page_no) or b.page == self.page_no

    def _handle_at(self, x: float, y: float) -> str | None:
        sel = self._sel()
        if sel is None or not self._visible(sel):
            return None
        r = self.HANDLE + 3
        for name, (hx, hy) in self._handle_points(self.boxes[sel]).items():
            if abs(x - hx) <= r and abs(y - hy) <= r:
                return name
        return None

    def _box_at(self, x: float, y: float) -> int | None:
        """(x, y) 아래 있는 상자 번호. 고른 상자, 그다음 나중에 그린 상자가 우선."""
        sel = self._sel()
        order = list(reversed(range(len(self.boxes))))
        if sel is not None:
            order.remove(sel)
            order.insert(0, sel)
        for idx in order:
            if not self._visible(idx):
                continue
            x0, y0, x1, y1 = self._box_coords(self.boxes[idx])
            if x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2:
                return idx
        return None

    # ------------------------------------------------------------------ 되돌리기
    def _push_history(self) -> None:
        self._history.append(list(self.boxes))   # Box 는 바꾸지 않고 새로 만들어 넣으므로 얕은 복사로 충분
        del self._history[:-100]

    def undo_box(self) -> None:
        if not self._history:
            self._set_status("더 되돌릴 것이 없습니다.")
            return
        self.boxes = self._history.pop()
        self._refresh_box_list()
        self._draw_boxes()
        self._set_status("한 단계 되돌렸습니다.")

    # ------------------------------------------------------------------ 마우스
    CURSORS = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
               "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
               "e": "sb_h_double_arrow", "w": "sb_h_double_arrow"}

    def on_motion(self, e) -> None:
        if self._drag is not None or not self.doc:
            return
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        if self._new_kind(e) != "page":     # Ctrl 을 누르고 있으면 언제나 새로 그리기
            if self.canvas.cget("cursor") != "crosshair":
                self.canvas.configure(cursor="crosshair")
            return
        handle = self._handle_at(x, y)
        if handle:
            cursor = self.CURSORS[handle]
        elif self._box_at(x, y) is not None:
            cursor = "fleur"          # 옮기기
        else:
            cursor = "crosshair"      # 새로 그리기
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def on_press(self, e) -> None:
        if not self.doc:
            return
        self.canvas.focus_set()   # 방향키·Delete 를 받기 위해
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        # Ctrl 을 누르고 있으면 상자 위에서도 옮기지 않고 새로 그린다
        drawing_with_keys = self._new_kind(e) != "page"
        handle = None if drawing_with_keys else self._handle_at(x, y)
        if handle:
            idx = self._sel()
            self._drag = {"kind": "resize", "idx": idx, "handle": handle, "start": (x, y),
                          "orig": self.boxes[idx], "before": list(self.boxes)}
            return
        idx = None if drawing_with_keys else self._box_at(x, y)
        if idx is not None:
            self._select(idx)
            self._drag = {"kind": "move", "idx": idx, "start": (x, y),
                          "orig": self.boxes[idx], "before": list(self.boxes)}
            self._draw_boxes()
            return
        # 빈 곳: 새 상자 그리기 (누른 키에 따라 종류가 정해진다 → _new_kind)
        self._select(None)
        self._draw_boxes()
        item = self.canvas.create_rectangle(x, y, x, y, outline=COLOR_PAGE, width=2, dash=(4, 2))
        label = self.canvas.create_text(x, y, anchor="sw", text="", font=self.font_bold, fill="white")
        label_bg = self.canvas.create_rectangle(x, y, x, y, fill=COLOR_PAGE, outline="")
        self.canvas.tag_lower(label_bg, label)
        self._drag = {"kind": "new", "start": (x, y), "item": item, "label": label, "label_bg": label_bg}
        self._update_new_feedback(e, x, y)

    # 새 상자 종류: (공통인가, 가릴 쪽, 안내 글, 색)
    NEW_KINDS = {
        "page": (False, MODE_DRAWN, "이 파일 · 이 쪽만", COLOR_PAGE),
        "file": (False, MODE_ALL, "이 파일 · 모든 쪽 (Ctrl)", COLOR_FILE),
        "all": (True, MODE_ALL, "모든 파일 · 모든 쪽 (Ctrl+Shift)", COLOR_ALL),
    }

    @staticmethod
    def _new_kind(e) -> str:
        """끌 때 누른 키: 없음 → 이 쪽만, Ctrl → 이 파일 모든 쪽, Ctrl+Shift → 모든 파일 모든 쪽."""
        ctrl = bool(e.state & 0x0004)
        shift = bool(e.state & 0x0001)
        if ctrl and shift:
            return "all"
        if ctrl:
            return "file"
        return "page"

    def _update_new_feedback(self, e, x: float, y: float) -> None:
        """그리는 중인 상자의 색과, 마우스 옆 안내 글(어떤 상자가 될지)을 바꾼다."""
        d = self._drag
        kind = self._new_kind(e)
        d["new_kind"] = kind
        _common, _mode, words, color = self.NEW_KINDS[kind]
        sx, sy = d["start"]
        self.canvas.coords(d["item"], sx, sy, x, y)
        self.canvas.itemconfigure(d["item"], outline=color, width=3 if kind != "page" else 2)
        self.canvas.itemconfigure(d["label"], text=words)
        self.canvas.coords(d["label"], x + 12, y - 6)
        bx0, by0, bx1, by1 = self.canvas.bbox(d["label"])
        self.canvas.coords(d["label_bg"], bx0 - 6, by0 - 3, bx1 + 6, by1 + 3)
        self.canvas.itemconfigure(d["label_bg"], fill=color)

    def on_drag(self, e) -> None:
        d = self._drag
        if d is None:
            return
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        sx, sy = d["start"]
        if d["kind"] == "new":
            self._update_new_feedback(e, x, y)
            return
        w, h = self._img_size
        dx, dy = (x - sx) / w, (y - sy) / h
        o: Box = d["orig"]
        clamp = lambda v, lo, hi: min(max(v, lo), hi)
        if d["kind"] == "move":
            bw, bh = o.x1 - o.x0, o.y1 - o.y0
            nx0 = clamp(o.x0 + dx, 0.0, 1.0 - bw)
            ny0 = clamp(o.y0 + dy, 0.0, 1.0 - bh)
            new = o.with_coords(nx0, ny0, nx0 + bw, ny0 + bh)
        else:  # resize
            hd = d["handle"]
            x0, y0, x1, y1 = o.x0, o.y0, o.x1, o.y1
            if "w" in hd:
                x0 = clamp(o.x0 + dx, 0.0, 1.0)
            if "e" in hd:
                x1 = clamp(o.x1 + dx, 0.0, 1.0)
            if "n" in hd:
                y0 = clamp(o.y0 + dy, 0.0, 1.0)
            if "s" in hd:
                y1 = clamp(o.y1 + dy, 0.0, 1.0)
            new = o.with_coords(x0, y0, x1, y1)
        self.boxes[d["idx"]] = new
        self._draw_boxes()

    def on_release(self, e) -> None:
        d = self._drag
        self._drag = None
        if d is None:
            return
        if d["kind"] == "new":
            for key in ("item", "label", "label_bg"):
                self.canvas.delete(d[key])
            x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
            x0, y0 = d["start"]
            if abs(x - x0) < MIN_DRAG or abs(y - y0) < MIN_DRAG:
                return
            kind = self._new_kind(e)   # 손을 뗄 때 누르고 있는 키로 정함(도중에 눌러도 됨)
            common, mode, words, _color = self.NEW_KINDS[kind]
            fx0, fy0 = self._to_fraction(x0, y0)
            fx1, fy1 = self._to_fraction(x, y)
            box = Box(self.page_no, fx0, fy0, fx1, fy1,
                      file=None if common else str(self.ref_path),
                      page_mode=mode).normalized()
            if box.x1 - box.x0 <= 0 or box.y1 - box.y0 <= 0:
                return   # 페이지 바깥만 그린 경우
            self._push_history()
            self.boxes.append(box)
            self._refresh_box_list(select=len(self.boxes) - 1)
            self._draw_boxes()
            self._set_status(f"새 상자: {words.split(' (')[0]} 가립니다. 고른 뒤 오른쪽에서 바꿀 수 있습니다.")
            return
        # 옮기기·크기 고치기 마무리
        idx = d["idx"]
        new = self.boxes[idx].normalized()
        w, h = self._img_size
        if (new.x1 - new.x0) * w < MIN_DRAG or (new.y1 - new.y0) * h < MIN_DRAG:
            new = d["orig"]   # 너무 작게 줄이면 원래대로
        self.boxes[idx] = new
        if new != d["orig"]:
            self._history.append(d["before"])
            del self._history[:-100]
        self._refresh_box_list(select=idx)
        self._draw_boxes()

    def on_right_click(self, e) -> None:
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        idx = self._box_at(x, y)
        if idx is not None:
            self._push_history()
            del self.boxes[idx]
            self._refresh_box_list()
            self._draw_boxes()

    def nudge(self, dx_px: int, dy_px: int) -> str:
        """방향키로 고른 상자를 조금씩 옮긴다."""
        sel = self._sel()
        if sel is None or not self._visible(sel):
            return "break"
        w, h = self._img_size
        o = self.boxes[sel]
        bw, bh = o.x1 - o.x0, o.y1 - o.y0
        nx0 = min(max(o.x0 + dx_px / w, 0.0), 1.0 - bw)
        ny0 = min(max(o.y0 + dy_px / h, 0.0), 1.0 - bh)
        new = o.with_coords(nx0, ny0, nx0 + bw, ny0 + bh)
        if new != o:
            self._push_history()
            self.boxes[sel] = new
            self._draw_boxes()
        return "break"

    # ------------------------------------------------------------------ 상자 목록
    # 목록에는 '지금 보는 파일'에 쓰이는 상자(공통 + 이 파일만)만 보인다.
    # self._list_map[목록 줄 번호] = self.boxes 안의 번호
    def _file_box_indices(self) -> list[int]:
        if self.ref_path is None:
            return list(range(len(self.boxes)))     # PDF를 안 열었으면(위치만 불러온 경우) 전부
        return [i for i, b in enumerate(self.boxes) if b.belongs_to(self.ref_path)]

    def _sels(self) -> list[int]:
        """목록에서 고른 상자들(self.boxes 번호)."""
        return [self._list_map[r] for r in self.lst_boxes.curselection()
                if r < len(self._list_map) and self._list_map[r] < len(self.boxes)]

    def _sel(self) -> int | None:
        """고른 상자가 딱 하나면 그 번호(옮기기·크기 고치기용), 아니면 None."""
        sels = self._sels()
        return sels[0] if len(sels) == 1 else None

    def _select(self, idx: int | list[int] | None) -> None:
        self.lst_boxes.selection_clear(0, "end")
        idxs = idx if isinstance(idx, list) else ([] if idx is None else [idx])
        for i in idxs:
            if i in self._list_map:
                row = self._list_map.index(i)
                self.lst_boxes.selection_set(row)
                self.lst_boxes.see(row)
        self._sync_scope_ui()

    def _refresh_box_list(self, select: int | list[int] | None = None) -> None:
        self.lst_boxes.delete(0, "end")
        self._list_map = self._file_box_indices()
        for n, idx in enumerate(self._list_map, 1):
            b = self.boxes[idx]
            kind = "모든 파일" if b.is_common else "이 파일"
            where = "쪽 범위 확인 필요" if b.range_error() else b.pages_words()
            self.lst_boxes.insert("end", f"  상자 {n}    {kind}, {where}")
            color = box_color(b, text=True)
            self.lst_boxes.itemconfigure(n - 1, foreground=color, selectforeground=color)
        self._select(select)

    def _first_page_of(self, b: Box) -> int | None:
        """상자가 가리는 첫 쪽(0부터). 지금 문서에 없으면 None."""
        if not self.doc:
            return None
        for n in range(self.doc.page_count):
            if b.applies_to_page(n):
                return n
        return None

    def on_box_select(self, _e) -> None:
        sel = self._sel()
        self._sync_scope_ui()
        if sel is not None and self.doc:
            b = self.boxes[sel]
            if not self._visible(sel) or not b.applies_to_page(self.page_no):
                # 고른 상자가 이 쪽에 없으면, 그 상자가 가리는 쪽(없으면 그린 쪽)으로 넘어간다
                target = self._first_page_of(b)
                if target is None and b.page < self.doc.page_count:
                    target = b.page
                if target is not None and target != self.page_no:
                    self.page_no = target
                    self._refresh_all(keep_selection=sel)
                    return
        self._draw_boxes()

    def delete_selected_box(self) -> None:
        sels = self._sels()
        if not sels:
            return
        common = any(self.boxes[i].is_common for i in sels)
        self._push_history()
        self.boxes = [b for i, b in enumerate(self.boxes) if i not in set(sels)]
        self._refresh_box_list()
        self._draw_boxes()
        if common:
            self._set_status("모든 파일 상자를 지웠습니다(모든 파일에서 빠짐). Ctrl+Z로 되돌릴 수 있습니다.")

    def clear_boxes(self) -> None:
        if not self.boxes:
            return
        own = [i for i, b in enumerate(self.boxes)
               if self.ref_path is not None and b.file == str(self.ref_path)]
        choices = (["이 파일만의 상자"] if own else []) + ["모든 상자 (다른 파일 포함)", "취소"]
        pick = ask_choice(self.root, APP_TITLE, "어떤 상자를 지울까요?\n(지운 뒤 Ctrl+Z로 되돌릴 수 있습니다)",
                          choices)
        if pick == "이 파일만의 상자":
            self._push_history()
            self.boxes = [b for i, b in enumerate(self.boxes) if i not in set(own)]
        elif pick == "모든 상자 (다른 파일 포함)":
            self._push_history()
            self.boxes.clear()
        else:
            return
        self._refresh_box_list()
        self._draw_boxes()

    def save_positions(self) -> None:
        idxs = self._file_box_indices()
        if not idxs:
            messagebox.showinfo(APP_TITLE, "저장할 상자가 없습니다. 먼저 가릴 곳을 그려 주세요.")
            return
        path = filedialog.asksaveasfilename(
            title="가릴 위치 저장 (지금 보는 파일의 상자 배치)", defaultextension=".json",
            initialfile="가릴위치.json", filetypes=[("가릴 위치 파일", "*.json")],
        )
        if path:
            # 다음에 다른 파일에 쓸 수 있도록, 지금 보는 파일의 상자를 '공통'으로 저장한다
            boxes = [replace(self.boxes[i], file=None) for i in idxs]
            save_template(path, boxes, self.ref_aspect)
            self._set_status(f"상자 {len(boxes)}개의 위치를 저장했습니다: {path}")

    def load_positions(self) -> None:
        path = filedialog.askopenfilename(title="가릴 위치 불러오기", filetypes=[("가릴 위치 파일", "*.json")])
        if not path:
            return
        try:
            boxes, aspect = load_template(path)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"위치 파일을 읽을 수 없습니다.\n{e}")
            return
        boxes = [replace(b, file=None) for b in boxes]   # 불러온 위치는 공통 상자로
        if self.boxes:
            pick = ask_choice(self.root, APP_TITLE,
                              f"불러온 상자 {len(boxes)}개(공통)를 어떻게 할까요?",
                              ["지금 상자에 더하기", "지금 상자를 모두 바꾸기", "취소"])
            if pick == "지금 상자에 더하기":
                self._push_history()
                boxes = self.boxes + boxes
            elif pick == "지금 상자를 모두 바꾸기":
                self._push_history()
            else:
                return
        self.boxes = boxes
        if self.doc is None:
            self.ref_aspect = aspect
        self._refresh_all()
        self._set_status(f"가릴 위치를 불러왔습니다. (공통 상자 — 목록의 모든 파일에 적용)")

    # ------------------------------------------------------------------ 대상 파일
    def _add_targets(self, paths) -> None:
        added = 0
        for p in paths:
            p = Path(p).resolve()
            if p.suffix.lower() == ".pdf" and p not in self.targets:
                self.targets.append(p)
                added += 1
        if self.out_dir is None and self.targets:
            self.out_dir = self.targets[0].parent / "가림결과"
        self._refresh_targets()
        self._set_status(f"파일 {added}개를 추가했습니다.")

    def add_target_files(self) -> None:
        paths = filedialog.askopenfilenames(title="가릴 PDF 고르기 (여러 개 고를 수 있음)",
                                            filetypes=[("PDF 파일", "*.pdf")])
        if paths:
            self._add_targets(paths)

    def add_target_folder(self) -> None:
        folder = filedialog.askdirectory(title="PDF가 들어 있는 폴더 고르기")
        if not folder:
            return
        out = self.out_dir.resolve() if self.out_dir else None
        pdfs = sorted(
            p for p in Path(folder).iterdir()
            if p.is_file() and p.suffix.lower() == ".pdf" and p.parent.resolve() != out
        )
        if not pdfs:
            messagebox.showinfo(APP_TITLE, "그 폴더에는 PDF 파일이 없습니다.")
            return
        self._add_targets(pdfs)

    def remove_targets(self) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            messagebox.showinfo(APP_TITLE, "목록에서 뺄 파일을 먼저 눌러 고르세요.")
            return
        for i in reversed(sel):
            del self.targets[i]
        # 화면에 보던 파일을 뺐으면, 남은 파일 중 첫 번째를 보여 준다
        if self.ref_path is not None and self.ref_path not in self.targets:
            if self.targets:
                self.load_reference(self.targets[0])
                return
            if self.doc:
                self.doc.close()
            self.doc = None
            self.ref_path = None
            self.page_no = 0
            self._refresh_all()
            return
        self._refresh_targets()

    def _refresh_targets(self) -> None:
        self.lst_targets.delete(0, "end")
        for p in self.targets:
            mark = "    (화면에 열림)" if p == self.ref_path else ""
            self.lst_targets.insert("end", "  " + p.name + mark)
        for i, p in enumerate(self.targets):
            if p == self.ref_path:
                self.lst_targets.itemconfigure(i, foreground=ACCENT, selectforeground=ACCENT)
        self.lbl_out.configure(text=str(self.out_dir) if self.out_dir else "(파일을 고르면 정해집니다)")

    def choose_out_dir(self) -> None:
        folder = filedialog.askdirectory(title="결과를 저장할 폴더 고르기")
        if folder:
            self.out_dir = Path(folder)
            self._refresh_targets()

    # ------------------------------------------------------------------ 미리보기·확정
    def _check_ready(self) -> bool:
        """가릴 곳·파일·쪽 범위가 갖춰졌는지 본다."""
        if not self.boxes:
            messagebox.showwarning(APP_TITLE, "가릴 곳이 없습니다. PDF에 네모를 먼저 그려 주세요.")
            return False
        if not self.targets:
            messagebox.showwarning(APP_TITLE, "가릴 파일이 없습니다. '파일 추가'로 골라 주세요.")
            return False
        used = [i for i, b in enumerate(self.boxes) if any(b.belongs_to(t) for t in self.targets)]
        bad = [i for i in used if self.boxes[i].range_error()]
        if bad:
            i = bad[0]
            b = self.boxes[i]
            # 그 상자가 있는 파일·쪽으로 가서 골라 준다
            if not b.is_common and b.file != str(self.ref_path):
                self.load_reference(Path(b.file))
            self._refresh_box_list(select=i)
            self.on_box_select(None)
            messagebox.showwarning(APP_TITLE, f"쪽 범위를 잘못 적은 상자가 {len(bad)}개 있습니다.\n"
                                              f"고른 상자의 '쪽 범위'를 고쳐 주세요.\n\n{b.range_error()}")
            self.ent_range.focus_set()
            return False
        return True

    def _aspect_for(self, boxes: list[Box]) -> float | None:
        """종이 크기 비교 기준. 공통 상자가 있을 때만 비교한다
        ('이 파일만' 상자는 그 파일 위에 직접 그린 것이므로 비교할 필요가 없다)."""
        return self.ref_aspect if any(b.is_common for b in boxes) else None

    @staticmethod
    def _result_notes(r: Result) -> list[str]:
        notes = []
        if r.size_mismatch_pages:
            notes.append(f"종이 크기·방향이 기준과 다른 쪽 {r.size_mismatch_pages}개")
        if r.skipped_boxes:
            notes.append(f"쪽 수가 모자라 못 가린 상자 {r.skipped_boxes}개")
        if r.pages_redacted == 0:
            notes.append(f"가린 쪽이 없음 (이 파일은 {r.page_count}쪽뿐)")
        elif r.range_beyond:
            notes.append(f"쪽 범위 일부가 없음 (이 파일은 {r.page_count}쪽뿐)")
        return notes

    def preview(self) -> None:
        """저장하지 않고, 가릴 파일마다 가린 모습을 메모리에서 만들어 보여 준다."""
        if not self._check_ready():
            return
        all_boxes = list(self.boxes)   # 미리보기를 연 순간의 상자로 고정

        def make_loader(src: Path):
            boxes = boxes_for_file(all_boxes, src)
            aspect = self._aspect_for(boxes)

            def load():
                doc, r = preview_redacted(src, boxes, aspect)
                if r.error:
                    return None, f"⚠ {r.error}"
                if not boxes:
                    return doc, "⚠ 이 파일에는 상자가 없어 가리지 않습니다. (확정할 때 건너뜁니다)"
                notes = self._result_notes(r)
                return doc, ("⚠ 확인 필요: " + ", ".join(notes)) if notes else ""
            return load

        items = [(p.name, make_loader(p)) for p in self.targets]
        # 지금 화면에서 편집 중인 파일을 먼저 보여 준다(목록 순서는 그대로)
        start = self.targets.index(self.ref_path) if self.ref_path in self.targets else 0
        PreviewWindow(self.root, items, saved=False, scale=self.s, font_bold=self.font_bold, start=start)

    def run(self) -> None:
        if not self._check_ready():
            return
        if self.out_dir is None:
            self.out_dir = self.targets[0].parent / "가림결과"
        out_dir = self.out_dir
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"저장 폴더를 만들 수 없습니다.\n{e}")
            return

        plan = [(src, boxes_for_file(self.boxes, src)) for src in self.targets]
        todo = [(src, bx) for src, bx in plan if bx]
        no_box = [src for src, bx in plan if not bx]
        if not todo:
            messagebox.showwarning(APP_TITLE, "목록의 어느 파일에도 상자가 없습니다. 가릴 곳을 먼저 그려 주세요.")
            return
        n_common = sum(1 for b in self.boxes if b.is_common)
        lines = [f"파일 {len(todo)}개에서 상자 자리를 가리고 그 아래 내용을 지웁니다."]
        if n_common:
            lines.append(f"(공통 상자 {n_common}개는 모든 파일에, '이 파일만' 상자는 그 파일에만)")
        if no_box:
            lines.append(f"\n상자가 없는 파일 {len(no_box)}개는 건너뜁니다: "
                         + ", ".join(p.name for p in no_box[:5]) + (" …" if len(no_box) > 5 else ""))
        if not messagebox.askyesno(
            APP_TITLE,
            "\n".join(lines) + "\n\n"
            "• 원본 파일은 그대로 두고, '파일이름_가림.pdf' 라는 새 파일로 저장합니다.\n"
            "• 확정하면 새 파일에서는 검은 상자를 옮기거나 떼어 낼 수 없고,\n"
            "  가린 내용도 되살릴 수 없습니다.\n"
            "• 문서 속성(제목·작성자)·책갈피·첨부 파일 같은 숨은 정보도 함께 지웁니다.\n"
            "• 위치가 어긋나거나 상자 밖으로 나온 글자는 지워지지 않습니다.\n"
            "  밖으로 내보내기 전에 결과 파일을 꼭 직접 열어 확인하세요.\n\n"
            f"저장 폴더: {out_dir}\n\n확정할까요?",
        ):
            return

        self.btn_run.configure(state="disabled")
        self.root.configure(cursor="watch")
        ok: list[Result] = []
        failed, warn = [], []
        try:
            for i, (src, boxes) in enumerate(todo, 1):
                self._set_status(f"처리 중 {i}/{len(todo)}: {src.name}")
                self.root.update()
                dst = unique_output_path(out_dir, src)
                r = redact_pdf(src, dst, boxes, ref_aspect=self._aspect_for(boxes))
                if r.error:
                    failed.append(f"• {src.name}: {r.error}")
                    continue
                ok.append(r)
                notes = self._result_notes(r)
                if notes:
                    warn.append(f"• {src.name}: " + ", ".join(notes))
        finally:
            self.btn_run.configure(state="normal")
            self.root.configure(cursor="")

        msg = f"완료: 새 파일 {len(ok)}개 저장, 실패 {len(failed)}개\n저장 폴더: {out_dir}"
        if ok:
            names = [r.dst.name for r in ok if r.dst]
            msg += "\n\n[만든 파일]\n" + "\n".join(f"• {n}" for n in names[:10])
            if len(names) > 10:
                msg += f"\n  … 외 {len(names) - 10}개"
        hidden = [f"• {r.src.name}: " + ", ".join(r.hidden_removed) for r in ok if r.hidden_removed]
        if hidden:
            msg += "\n\n[함께 지운 숨은 정보]\n" + "\n".join(hidden[:10])
            if len(hidden) > 10:
                msg += f"\n  … 외 {len(hidden) - 10}개"
        if warn:
            msg += "\n\n[꼭 열어서 확인하세요 — 위치가 어긋났을 수 있음]\n" + "\n".join(warn[:15])
        if failed:
            msg += "\n\n[실패]\n" + "\n".join(failed[:15])
        if no_box:
            msg += f"\n\n[상자가 없어 건너뛴 파일 {len(no_box)}개]\n" + "\n".join(f"• {p.name}" for p in no_box[:10])
        if ok:
            msg += ("\n\n밖으로 내보내기 전에 결과 파일을 꼭 직접 열어, 가려야 할 곳이 모두 가려졌는지 확인하세요."
                    "\n(위치가 어긋나거나 상자 밖으로 나온 글자는 지워지지 않습니다)")
        self._set_status(f"완료: 새 파일 {len(ok)}개 저장, 실패 {len(failed)}개")

        choices = (["결과 미리보기", "결과 폴더 열기"] if ok else []) + ["닫기"]
        pick = ask_choice(self.root, APP_TITLE, msg, choices)
        if pick == "결과 미리보기":
            self.show_saved(ok)
        elif pick == "결과 폴더 열기":
            try:
                os.startfile(out_dir)  # type: ignore[attr-defined]
            except Exception:
                pass

    def show_saved(self, results: list[Result]) -> None:
        """저장된 결과 파일을 미리보기 창으로 보여 준다(파일을 붙잡지 않게 메모리로 읽음)."""
        def make_loader(path: Path):
            def load():
                return pymupdf.open(stream=path.read_bytes(), filetype="pdf"), ""
            return load

        saved = [r for r in results if r.dst]
        items = [(r.dst.name, make_loader(r.dst)) for r in saved]
        # 지금 편집 중인 파일의 결과를 먼저 보여 준다
        start = next((i for i, r in enumerate(saved)
                      if self.ref_path is not None and Path(r.src).resolve() == self.ref_path), 0)
        if items:
            PreviewWindow(self.root, items, saved=True, scale=self.s, font_bold=self.font_bold, start=start)

    # ------------------------------------------------------------------ 공통
    def _set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _refresh_all(self, keep_selection: int | None = None) -> None:
        if self.doc:
            self.lbl_page.configure(text=f"{self.page_no + 1} / {self.doc.page_count} 쪽")
            self.lbl_file.configure(text=f"보는 파일: {self.ref_path.name}" if self.ref_path else "")
            self.btn_prev.configure(state="normal" if self.page_no > 0 else "disabled")
            self.btn_next.configure(state="normal" if self.page_no < self.doc.page_count - 1 else "disabled")
        else:
            self.lbl_page.configure(text="")
            self.btn_prev.configure(state="disabled")
            self.btn_next.configure(state="disabled")
        self._refresh_box_list(select=keep_selection)
        self._refresh_targets()
        self._render_page()
        if not self.status.cget("text"):
            self._set_status("원본은 그대로 두고 '파일이름_가림.pdf'로 따로 저장합니다. "
                             "파일은 이 컴퓨터 안에서만 처리하며 인터넷으로 보내지 않습니다.")


def main() -> None:
    enable_dpi_awareness()
    root = tk.Tk()

    def report(exc, val, tb):
        messagebox.showerror(APP_TITLE, "예상하지 못한 오류가 났습니다.\n\n"
                             + "".join(traceback.format_exception_only(exc, val)))
        if sys.stderr is not None:                 # exe(창만 있는 프로그램)에는 출력 창이 없다
            traceback.print_exception(exc, val, tb)

    root.report_callback_exception = report
    # 창 아이콘: exe 안에 함께 묶인 파일(_MEIPASS) 또는 이 폴더의 아이콘
    icon = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "아이콘.ico"
    if icon.exists():
        try:
            root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass
    app = App(root)
    enable_file_drop(root, app.on_files_dropped)   # 탐색기에서 창으로 끌어다 놓기
    if len(sys.argv) > 1:                          # exe·bat 아이콘 위에 끌어다 놓은 경우
        root.after(100, lambda: app.on_files_dropped(sys.argv[1:]))
    root.mainloop()


if __name__ == "__main__":
    main()
