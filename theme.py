"""화면 색·글꼴·버튼 모양을 한곳에서 정한다.

모양의 중심은 '검은 가림 막대' 하나다. 프로그램 이름, 단계 번호, 확정 버튼이
모두 검은 막대 모양이고, 나머지는 흰 종이·옅은 회색 책상·가는 선으로 조용히 둔다.
글꼴은 상업적 이용까지 무료인 글꼴만 쓴다(Noto Sans KR → 나눔고딕 → 함초롬돋움).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont, ttk

# ---------------------------------------------------------------- 색
INK = "#1F242C"          # 글씨
MUTED = "#69727D"        # 흐린 글씨(설명)
FAINT = "#A9B0B8"        # 잠긴 글씨
PAPER = "#FFFFFF"        # 작업 칸·도구 막대
SOFT = "#F3F5F7"         # 목록 바탕·상태 줄·마우스 올림
PRESS = "#E6E9ED"        # 누름
BTN = "#ECEFF3"          # 보통 버튼
BTN_HOVER = "#E0E4EA"
BTN_PRESS = "#D4DAE1"
RULE = "#DCE0E5"         # 가는 선
DESK = "#E7EAEE"         # PDF 뒤 바탕
SHADOW = "#C9CED5"       # 종이 그림자
BAR = "#000000"          # 가림 막대(실제로 칠하는 색과 같게)
BAR_HOVER = "#30353D"
ACCENT = "#1F5FBF"       # 고른 상자·지금 보는 파일·입력칸 테두리
ACCENT_SOFT = "#E3ECFA"  # 목록에서 고른 줄
DANGER = "#C0392B"       # 잘못 적은 쪽 범위 등


def pick_font_family(root: tk.Misc) -> str:
    """무료 글꼴을 우선 쓴다(맑은 고딕·굴림 등은 쓰지 않음)."""
    families = set(tkfont.families(root))
    for name in ("Noto Sans KR", "나눔고딕", "NanumGothic", "함초롬돋움"):
        if name in families:
            return name
    return tkfont.nametofont("TkDefaultFont").actual("family")


class Fonts:
    def __init__(self, root: tk.Misc) -> None:
        fam = pick_font_family(root)
        families = set(tkfont.families(root))
        medium = f"{fam} Medium" if f"{fam} Medium" in families else fam
        self.family = fam
        self.body = (fam, 10)
        self.small = (fam, 9)
        self.medium = (medium, 10)
        self.bold = (fam, 10, "bold")
        self.head = (fam, 11, "bold")
        self.big = (fam, 12, "bold")
        self.title = (fam, 15, "bold")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family=fam, size=10)


def apply_theme(root: tk.Misc, s: float = 1.0) -> Fonts:
    """ttk 모양을 정한다. 창을 만든 뒤 한 번 부른다."""
    f = Fonts(root)
    px = lambda v: max(1, int(v * s))
    st = ttk.Style(root)
    st.theme_use("clam")      # 색을 마음대로 바꿀 수 있는 기본 테마

    st.configure(".", background=PAPER, foreground=INK, font=f.body,
                 bordercolor=RULE, lightcolor=PAPER, darkcolor=PAPER,
                 troughcolor=SOFT, focuscolor=ACCENT, selectbackground=ACCENT_SOFT,
                 selectforeground=INK, insertcolor=INK)
    st.configure("TFrame", background=PAPER)
    st.configure("TLabel", background=PAPER, foreground=INK)
    st.configure("Muted.TLabel", foreground=MUTED, font=f.small)
    st.configure("Head.TLabel", font=f.head)
    st.configure("Sub.TLabel", font=f.bold)
    st.configure("Status.TLabel", background=SOFT, foreground=MUTED, font=f.small,
                 padding=(px(14), px(5)))
    st.configure("TSeparator", background=RULE)

    # 보통 버튼: 옅은 회색으로 채운 납작한 버튼
    st.configure("TButton", background=BTN, foreground=INK, font=f.medium,
                 bordercolor=BTN, lightcolor=BTN, darkcolor=BTN,
                 relief="flat", padding=(px(11), px(5)), focusthickness=0)
    st.map("TButton",
           background=[("disabled", SOFT), ("pressed", BTN_PRESS), ("active", BTN_HOVER)],
           lightcolor=[("disabled", SOFT), ("pressed", BTN_PRESS), ("active", BTN_HOVER)],
           darkcolor=[("disabled", SOFT), ("pressed", BTN_PRESS), ("active", BTN_HOVER)],
           bordercolor=[("focus", ACCENT), ("disabled", SOFT), ("pressed", BTN_PRESS),
                        ("active", BTN_HOVER)],
           foreground=[("disabled", FAINT)])

    # 도구 막대 버튼: 테두리 없이, 마우스를 올리면만 옅게
    st.configure("Tool.TButton", background=PAPER, bordercolor=PAPER, padding=(px(9), px(5)))
    st.map("Tool.TButton",
           background=[("disabled", PAPER), ("pressed", PRESS), ("active", SOFT)],
           bordercolor=[("pressed", PRESS), ("active", SOFT), ("focus", PAPER)],
           lightcolor=[("pressed", PRESS), ("active", SOFT)],
           darkcolor=[("pressed", PRESS), ("active", SOFT)],
           foreground=[("disabled", FAINT)])

    # 확정 버튼: 검은 가림 막대
    st.configure("Bar.TButton", background=BAR, foreground=PAPER, font=f.big,
                 bordercolor=BAR, lightcolor=BAR, darkcolor=BAR, padding=(px(14), px(11)))
    st.map("Bar.TButton",
           background=[("disabled", PRESS), ("pressed", BAR), ("active", BAR_HOVER)],
           bordercolor=[("disabled", PRESS), ("active", BAR_HOVER)],
           lightcolor=[("disabled", PRESS), ("active", BAR_HOVER)],
           darkcolor=[("disabled", PRESS), ("active", BAR_HOVER)],
           foreground=[("disabled", FAINT)])

    # 작은 창의 첫 버튼: 검은 바탕(보통 크기)
    st.configure("Primary.TButton", background=BAR, foreground=PAPER, bordercolor=BAR,
                 lightcolor=BAR, darkcolor=BAR, padding=(px(14), px(6)))
    st.map("Primary.TButton",
           background=[("pressed", BAR), ("active", BAR_HOVER)],
           bordercolor=[("focus", ACCENT), ("active", BAR_HOVER)],
           lightcolor=[("active", BAR_HOVER)], darkcolor=[("active", BAR_HOVER)])

    st.configure("TEntry",fieldbackground=PAPER, bordercolor=RULE, lightcolor=PAPER,
                 darkcolor=PAPER, padding=(px(6), px(4)))
    st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
           fieldbackground=[("disabled", SOFT)], foreground=[("disabled", FAINT)])

    st.configure("TCombobox", fieldbackground=PAPER, background=PAPER, bordercolor=RULE,
                 lightcolor=PAPER, darkcolor=PAPER, arrowcolor=MUTED, padding=(px(6), px(4)))
    st.map("TCombobox", fieldbackground=[("readonly", PAPER)], bordercolor=[("focus", ACCENT)],
           lightcolor=[("focus", ACCENT)], selectbackground=[("readonly", PAPER)],
           selectforeground=[("readonly", INK)], background=[("active", SOFT)])
    root.option_add("*TCombobox*Listbox.font", f.body)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_SOFT)
    root.option_add("*TCombobox*Listbox.selectForeground", INK)

    for orient in ("Vertical", "Horizontal"):
        st.configure(f"{orient}.TScrollbar", background=PRESS, troughcolor=PAPER,
                     bordercolor=PAPER, lightcolor=PRESS, darkcolor=PRESS,
                     arrowcolor=MUTED, gripcount=0, arrowsize=px(12))
        st.map(f"{orient}.TScrollbar", background=[("active", RULE)],
               lightcolor=[("active", RULE)], darkcolor=[("active", RULE)])
        st.configure(f"Desk.{orient}.TScrollbar", troughcolor=DESK, bordercolor=DESK,
                     background="#C3C9D0", lightcolor="#C3C9D0", darkcolor="#C3C9D0")

    root.configure(background=PAPER)
    return f


def style_listbox(lb: tk.Listbox, fonts: Fonts) -> None:
    """목록 칸: 옅은 바탕, 가는 테두리, 고른 줄은 옅은 파랑."""
    lb.configure(background=SOFT, foreground=INK, font=fonts.body, relief="flat", borderwidth=0,
                 highlightthickness=1, highlightbackground=RULE, highlightcolor=ACCENT,
                 selectbackground=ACCENT_SOFT, selectforeground=INK, selectborderwidth=0,
                 activestyle="none")


def bar_label(parent: tk.Misc, text: str, font, padx: int = 6) -> tk.Label:
    """검은 가림 막대 위에 흰 글씨(이름표·단계 번호)."""
    return tk.Label(parent, text=text, bg=BAR, fg=PAPER, font=font, padx=padx, pady=0, bd=0)


def hairline(parent: tk.Misc, **pack) -> tk.Frame:
    """가는 가로선."""
    line = tk.Frame(parent, height=1, bg=RULE, bd=0)
    line.pack(fill="x", **pack)
    return line


def key_chip(parent: tk.Misc, text: str, fonts: Fonts) -> tk.Label:
    """키보드 글쇠 모양 글씨(Ctrl, Shift)."""
    return tk.Label(parent, text=text, bg=PRESS, fg=INK, font=fonts.small, padx=5, pady=0, bd=0)


def tint(hex_color: str, amount: float) -> str:
    """색을 흰색 쪽으로 amount(0~1)만큼 옅게."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: int(c + (255 - c) * amount)
    return f"#{mix(r):02x}{mix(g):02x}{mix(b):02x}"


def draw_page_shadow(canvas: tk.Canvas, x: float, y: float, w: float, h: float, s: float = 1.0) -> None:
    """종이가 책상 위에 살짝 떠 있는 그림자."""
    o = max(1, int(2 * s))
    canvas.create_rectangle(x + o, y + o * 2, x + w + o, y + h + o * 2, fill="#D5DAE0", outline="")
    canvas.create_rectangle(x - 1, y - 1, x + w, y + h, fill="", outline=SHADOW)
