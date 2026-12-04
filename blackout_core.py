"""PDF 가리기 핵심 기능 (화면 없음).

이 모듈은 PDF 글자의 뜻을 읽거나 분석하지 않는다. 사용자가 정한 위치(페이지 대비 비율)에
검은 상자를 놓고, 그 상자 아래 들어 있는 글자·그림·선·입력칸을 파일에서 실제로 지운다.
파일은 이 컴퓨터 안에서만 처리하며 어디로도 보내지 않는다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field, fields, replace
from pathlib import Path

import pymupdf

# ---- 상자가 가릴 쪽 ----
MODE_DRAWN = "drawn"   # 상자를 그린 쪽에만
MODE_ALL = "all"       # 모든 쪽
MODE_RANGE = "range"   # 정한 쪽 범위에만


def parse_page_range(text: str) -> list[tuple[int, int | None]]:
    """'2-5, 8, 10-' 같은 글을 [(2,5), (8,8), (10,None)] 로 바꾼다. 쪽 번호는 1부터.

    '10-' 은 10쪽부터 끝까지, '-3' 은 1쪽부터 3쪽까지. '~' 도 '-' 로 받는다.
    잘못 적으면 ValueError(한국어 설명)를 낸다.
    """
    cleaned = text.replace("~", "-").replace("쪽", "").replace("，", ",")
    parts = [p.strip() for p in cleaned.replace(" ", ",").split(",") if p.strip()]
    if not parts:
        raise ValueError("가릴 쪽 범위를 적어 주세요. 예: 2-5, 8, 10-")
    ranges: list[tuple[int, int | None]] = []
    for part in parts:
        try:
            if "-" in part:
                a, _, b = part.partition("-")
                start = int(a) if a.strip() else 1
                end = int(b) if b.strip() else None
            else:
                start = end = int(part)
        except ValueError:
            raise ValueError(f"'{part}' 를 쪽 번호로 읽을 수 없습니다. 예: 2-5, 8, 10-") from None
        if start < 1 or (end is not None and end < 1):
            raise ValueError("쪽 번호는 1부터 셉니다.")
        if end is not None and end < start:
            raise ValueError(f"'{part}': 앞 번호가 뒤 번호보다 큽니다.")
        ranges.append((start, end))
    return ranges


def range_max_end(ranges: list[tuple[int, int | None]]) -> int | None:
    """범위에 적힌 가장 큰 쪽 번호('10-' 은 10으로 셈)."""
    ends = [e if e is not None else s for s, e in ranges]
    return max(ends) if ends else None


@dataclass
class Box:
    """가릴 상자 하나. 좌표는 '화면에 보이는 페이지' 기준 비율(0~1)이다.

    page: 상자를 그린 쪽 번호(0부터).
    file: 이 상자를 쓸 파일의 경로. None 이면 '공통' — 목록의 모든 파일에 적용한다.
    page_mode / page_range: 이 상자가 가릴 쪽 (그린 쪽에만 / 모든 쪽 / 쪽 범위).
    """

    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    file: str | None = None
    page_mode: str = MODE_DRAWN
    page_range: str = ""

    # -- 파일
    @property
    def is_common(self) -> bool:
        return self.file is None

    def belongs_to(self, path: str | Path | None) -> bool:
        """이 상자를 path 파일에 적용하는가."""
        return self.file is None or (path is not None and self.file == str(path))

    # -- 쪽
    def range_error(self) -> str | None:
        """쪽 범위를 잘못 적었으면 그 설명, 아니면 None."""
        if self.page_mode != MODE_RANGE:
            return None
        try:
            parse_page_range(self.page_range)
            return None
        except ValueError as e:
            return str(e)

    def applies_to_page(self, page_no: int) -> bool:
        """page_no(0부터) 쪽을 이 상자가 가리는가."""
        if self.page_mode == MODE_ALL:
            return True
        if self.page_mode == MODE_RANGE:
            try:
                ranges = parse_page_range(self.page_range)
            except ValueError:
                return False
            n = page_no + 1
            return any(s <= n and (e is None or n <= e) for s, e in ranges)
        return page_no == self.page

    def pages_words(self) -> str:
        """사람이 읽는 '가릴 쪽' 설명."""
        if self.page_mode == MODE_ALL:
            return "모든 쪽"
        if self.page_mode == MODE_RANGE:
            return f"{self.page_range.strip()}쪽" if self.page_range.strip() else "쪽 범위 미정"
        return f"{self.page + 1}쪽에만"

    # -- 좌표
    def with_coords(self, x0: float, y0: float, x1: float, y1: float) -> "Box":
        """좌표만 바꾼 새 상자(쪽·파일 정보는 그대로)."""
        return replace(self, x0=x0, y0=y0, x1=x1, y1=y1)

    def normalized(self) -> "Box":
        x0, x1 = sorted((self.x0, self.x1))
        y0, y1 = sorted((self.y0, self.y1))
        clamp = lambda v: min(max(v, 0.0), 1.0)
        return self.with_coords(clamp(x0), clamp(y0), clamp(x1), clamp(y1))


def boxes_for_file(boxes: list[Box], path: str | Path) -> list[Box]:
    """path 파일에 적용할 상자(공통 상자 + 그 파일만의 상자)."""
    return [b for b in boxes if b.belongs_to(path)]


def boxes_for_page(boxes: list[Box], page_no: int) -> list[Box]:
    return [b for b in boxes if b.applies_to_page(page_no)]


@dataclass
class Result:
    src: Path
    dst: Path | None
    boxes_applied: int = 0
    page_count: int = 0
    pages_redacted: int = 0         # 실제로 가린 쪽 수
    skipped_boxes: int = 0          # 그린 쪽이 이 파일에 없어서 못 놓은 상자 수
    range_beyond: bool = False      # 쪽 범위가 이 파일의 쪽 수를 넘음
    size_mismatch_pages: int = 0    # 기준 파일과 가로세로 비율이 다른 페이지 수
    hidden_removed: list[str] = field(default_factory=list)   # 함께 지운 숨은 정보(문서 속성 등)
    error: str | None = None


def _to_page_rect(page: pymupdf.Page, box: Box) -> pymupdf.Rect:
    """화면 기준 비율 → PDF 내부(회전 전) 좌표."""
    r = page.rect  # 회전이 반영된, 화면에 보이는 모양의 페이지
    shown = pymupdf.Rect(
        r.x0 + box.x0 * r.width,
        r.y0 + box.y0 * r.height,
        r.x0 + box.x1 * r.width,
        r.y0 + box.y1 * r.height,
    )
    return shown * page.derotation_matrix


def _open_checked(src: Path, res: Result, in_memory: bool = False) -> pymupdf.Document | None:
    """PDF를 연다. 못 열면 res.error 를 채우고 None.

    in_memory=True 이면 파일 내용을 메모리로 읽어 연다(미리보기 중에 원본 파일을 붙잡지 않게).
    """
    try:
        if in_memory:
            doc = pymupdf.open(stream=src.read_bytes(), filetype="pdf")
        else:
            doc = pymupdf.open(src)
    except Exception as e:  # 손상된 파일 등
        res.error = f"파일을 열 수 없습니다: {e}"
        return None
    if doc.needs_pass:
        res.error = "비밀번호가 걸린 PDF라서 건너뜁니다."
    elif not doc.is_pdf:
        res.error = "PDF 파일이 아닙니다."
    if res.error:
        doc.close()
        return None
    return doc


def redact_document(
    doc: pymupdf.Document,
    boxes: list[Box],
    ref_aspect: float | None,
    res: Result,
) -> None:
    """열린 문서(메모리 안)에서 상자 자리를 지운다. 저장은 하지 않는다."""
    res.page_count = doc.page_count
    boxes = [b.normalized() for b in boxes]
    res.skipped_boxes = sum(1 for b in boxes if b.page_mode == MODE_DRAWN and b.page >= doc.page_count)
    for b in boxes:
        if b.page_mode == MODE_RANGE and not b.range_error():
            if (range_max_end(parse_page_range(b.page_range)) or 0) > doc.page_count:
                res.range_beyond = True

    for page in doc:
        page_boxes = boxes_for_page(boxes, page.number)
        if not page_boxes:
            continue
        if ref_aspect:
            aspect = page.rect.width / page.rect.height
            if abs(aspect - ref_aspect) / ref_aspect > 0.02:
                res.size_mismatch_pages += 1

        rects = [_to_page_rect(page, b) for b in page_boxes]
        rects = [r for r in rects if not r.is_empty]

        # 1) 상자와 겹치는 입력칸·메모·링크를 통째로 지운다
        #    (기본 지우기 기능은 입력칸 안의 값을 남겨 두기 때문)
        for w in list(page.widgets()):
            if any(w.rect.intersects(r) for r in rects):
                page.delete_widget(w)
        for a in list(page.annots()):
            if any(a.rect.intersects(r) for r in rects):
                page.delete_annot(a)
        for link in page.get_links():
            if any(pymupdf.Rect(link["from"]).intersects(r) for r in rects):
                page.delete_link(link)

        # 2) 상자 아래 글자·그림·선을 지우고 검은색으로 칠한다
        #    (검은 칠은 쪽 내용 자체에 들어가므로, 결과 파일에서 상자를 옮기거나 떼어 낼 수 없다)
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,              # 그림은 겹친 부분만 검게
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,  # 상자 안에 다 들어간 선·도형 삭제
            text=pymupdf.PDF_REDACT_TEXT_REMOVE,                 # 겹친 글자 삭제
        )
        res.boxes_applied += len(rects)
        res.pages_redacted += 1

    # 3) 화면에 안 보이는 숨은 정보도 지운다(문서 속성·책갈피·첨부 파일 등)
    res.hidden_removed = remove_hidden_info(doc)


def remove_hidden_info(doc: pymupdf.Document) -> list[str]:
    """화면에는 안 보이지만 파일 속에 남아 이름 등이 새어 나갈 수 있는 정보를 지운다.

    지운 것의 이름(사람이 읽을 말)을 돌려준다. 화면에 보이는 내용(상자 밖의 글자·입력칸 값·링크,
    스캔본의 글자 층)은 건드리지 않는다.
    """
    removed: list[str] = []

    # 문서 속성: 제목·작성자·주제·키워드·만든 프로그램 (파일 → 속성에 보이는 값)
    meta = doc.metadata or {}
    if any(meta.get(k) for k in ("title", "author", "subject", "keywords", "creator", "producer")):
        removed.append("문서 속성(제목·작성자 등)")
    doc.set_metadata({})
    if doc.xref_xml_metadata():
        doc.del_xml_metadata()
        if "문서 속성(제목·작성자 등)" not in removed:
            removed.append("문서 속성(제목·작성자 등)")

    # 책갈피(목차): 학생 이름으로 된 책갈피가 있을 수 있다
    toc = doc.get_toc(simple=True)
    if toc:
        doc.set_toc([])
        removed.append(f"책갈피 {len(toc)}개")

    # 첨부 파일: 문서에 붙은 파일 + 쪽 위의 첨부 파일 표시
    attached = 0
    for name in doc.embfile_names():
        doc.embfile_del(name)
        attached += 1
    authors = 0
    thumbs = 0
    for page in doc:
        for a in list(page.annots()):
            if a.type[0] == pymupdf.PDF_ANNOT_FILE_ATTACHMENT:
                page.delete_annot(a)
                attached += 1
                continue
            if a.info.get("title"):               # 메모·주석을 단 사람 이름(/T)
                doc.xref_set_key(a.xref, "T", "null")
                authors += 1
        # 쪽 미리보기 그림: 가리기 전 모습이 작은 그림으로 남아 있을 수 있다
        if doc.xref_get_key(page.xref, "Thumb")[0] != "null":
            doc.xref_set_key(page.xref, "Thumb", "null")
            thumbs += 1
    if attached:
        removed.append(f"첨부 파일 {attached}개")
    if authors:
        removed.append(f"메모 작성자 이름 {authors}개")
    if thumbs:
        removed.append(f"쪽 미리보기 그림 {thumbs}개")

    # 자바스크립트(문서를 열 때 등에 실행되는 코드)
    def has_js() -> bool:
        for xref in range(1, doc.xref_length()):
            try:
                obj = doc.xref_object(xref, compressed=True)
            except Exception:
                continue
            if "/JavaScript" in obj or "/JS" in obj:
                return True
        return False

    if has_js():
        cat = doc.pdf_catalog()
        for key in ("OpenAction", "AA"):                      # 문서를 열 때·닫을 때 실행
            kind, val = doc.xref_get_key(cat, key)
            if kind == "null":
                continue
            text = doc.xref_object(int(val.split()[0])) if kind == "xref" else val
            if "/JavaScript" in text or "/JS" in text:
                doc.xref_set_key(cat, key, "null")
        if doc.xref_get_key(cat, "Names/JavaScript")[0] != "null":   # 문서 수준 스크립트 목록
            doc.xref_set_key(cat, "Names/JavaScript", "null")
        # 입력칸·링크에 붙은 스크립트
        doc.scrub(attached_files=False, clean_pages=False, embedded_files=False, hidden_text=False,
                  javascript=True, metadata=False, redactions=False, remove_links=False,
                  reset_fields=False, reset_responses=False, thumbnails=False, xml_metadata=False)
        removed.append("자바스크립트")
    return removed


def preview_redacted(
    src: str | Path,
    boxes: list[Box],
    ref_aspect: float | None = None,
) -> tuple[pymupdf.Document | None, Result]:
    """미리보기: 파일을 메모리로 읽어 가린 결과만 돌려준다. 아무것도 저장하지 않는다."""
    src = Path(src)
    res = Result(src=src, dst=None)
    doc = _open_checked(src, res, in_memory=True)
    if doc is None:
        return None, res
    try:
        redact_document(doc, boxes, ref_aspect, res)
    except Exception as e:
        res.error = f"처리 중 오류: {e}"
        doc.close()
        return None, res
    return doc, res


def redact_pdf(
    src: str | Path,
    dst: str | Path,
    boxes: list[Box],
    ref_aspect: float | None = None,
) -> Result:
    """src 를 열어 상자 위치를 지우고 dst(새 이름)로 저장한다. 원본은 건드리지 않는다."""
    src, dst = Path(src), Path(dst)
    res = Result(src=src, dst=None)
    if dst.exists() and src.resolve() == dst.resolve():
        res.error = "원본 파일에 덮어쓸 수 없습니다."
        return res
    if dst.exists():
        res.error = "같은 이름의 파일이 이미 있어 저장하지 않았습니다."
        return res

    doc = _open_checked(src, res)
    if doc is None:
        return res
    try:
        redact_document(doc, boxes, ref_aspect, res)
        dst.parent.mkdir(parents=True, exist_ok=True)
        # 새로 통째로 저장(덧붙여 저장하지 않음) + 쓰지 않는 옛 내용 정리
        # → 지운 내용이 파일 속에 남지 않게 한다
        doc.save(dst, garbage=4, deflate=True, clean=True)
        res.dst = dst
    except Exception as e:
        res.error = f"처리 중 오류: {e}"
    finally:
        doc.close()
    return res


def unique_output_path(folder: Path, src: Path, suffix: str = "_가림") -> Path:
    cand = folder / f"{src.stem}{suffix}.pdf"
    n = 2
    while cand.exists():
        cand = folder / f"{src.stem}{suffix}({n}).pdf"
        n += 1
    return cand


# ---- 상자 위치 저장/불러오기 (같은 양식을 다음에 또 쓸 때) ----

def save_template(path: str | Path, boxes: list[Box], ref_aspect: float | None) -> None:
    data = {
        "version": 3,
        "ref_aspect": ref_aspect,
        "boxes": [asdict(b) for b in boxes],
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_template(path: str | Path) -> tuple[list[Box], float | None]:
    """(상자들, 기준 가로세로 비율) 을 돌려준다. 예전 판(1·2판) 위치 파일도 읽는다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    # 예전 판은 '가릴 쪽' 을 파일 전체에 하나만 저장했다 → 상자마다 넣어 준다
    if "mode" in data:
        old_mode = data["mode"] if data["mode"] in (MODE_DRAWN, MODE_ALL, MODE_RANGE) else MODE_DRAWN
    else:
        old_mode = MODE_ALL if data.get("all_pages") else MODE_DRAWN
    old_range = str(data.get("page_range", ""))
    known = {f.name for f in fields(Box)}
    boxes = []
    for raw in data["boxes"]:
        b = {k: v for k, v in raw.items() if k in known}
        b.setdefault("page_mode", old_mode)
        b.setdefault("page_range", old_range)
        boxes.append(Box(**b))
    return boxes, data.get("ref_aspect")
