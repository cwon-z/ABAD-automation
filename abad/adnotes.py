"""Notes to the people running the slides, written into a 광고 card: find them, follow them, take them out.

A note asks the media team to show something: "(포스터 띄워 주세요)", "QR코드 화면에 띄워 주세요",
"포스터 첨부했습니다. 띄워주세요." It is followed (the item is shown as its picture, or its QR code goes on
its text slide) and taken out of the text, together with what is said to the team around it
("미디어팀 수고 많으십니다!", "QR코드는 맨 아래에 있어요."). Only 띄우다 asked of the media team counts, so
these stay on the slide:

* "인증 사진을 단톡방에 띄워 주세요", "휴대폰 화면에 입장 QR코드를 띄워 주세요" (shown somewhere else),
* "주일 예배 때 PPT 띄워 주실 수 있는 분을 찾습니다" (describes someone), "당선작은 화면에 띄워 줄게요" (a promise),
* "QR코드를 스캔해서 신청서를 띄우고 작성해 주세요" (something else is shown).

A line is cut into pieces (sentences, and the parts of a sentence between ", ", " / " and connective endings)
and a note takes only its own piece: "회비 3만 원, QR 띄워주세요" keeps "회비 3만 원".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# -- words --------------------------------------------------------------------------------------------------
QR_PATTERN = r"(?<![A-Za-z])QR(?=code|[^A-Za-z]|$)|큐알"  # "QR코드", "QR code", "QRcode", "큐알"
_QR_WORD = QR_PATTERN
QR_WORD = re.compile(_QR_WORD, re.IGNORECASE)
QR_HINT = re.compile(rf"{_QR_WORD}|링크|신청|접수", re.IGNORECASE)
URL = re.compile(r"(https?://|www\.)\S+|[\w.-]+\.(com|net|org|kr|gle|ly|me|io|co|page|link)(/\S*)?", re.IGNORECASE)
PICTURE_NOUN = re.compile(
    r"이미지|사진|포스터|웹\s*자보|자보|배너|홍보물|전단|카드\s*뉴스|그림|썸네일|인증샷|캡처|캡쳐", re.IGNORECASE
)
LINK_NOUN = re.compile(r"링크|URL", re.IGNORECASE)  # a link goes on the slide as its QR code
ATTACHMENT_NOUN = re.compile(r"첨부(?!한|된|했|합|해|하|드|될|되|됐|돼|함|할)|파일")  # "첨부 파일 띄워주세요": its picture
# The QR code's own picture: "QR 이미지", "QR코드 사진", "큐알 코드 이미지 파일".
QR_PICTURE = re.compile(rf"(?:{_QR_WORD})(?:\s*코드)?(?:\s*(?:이미지|사진|그림|파일))+", re.IGNORECASE)
# A word, with a QR code's name kept whole when it is spaced: "QR 코드를", "큐알 코드 이미지", "신청QR 코드".
_WORD = re.compile(rf"[^\s]*?(?:{_QR_WORD})(?:\s*코드)?(?:\s*(?:이미지|사진|그림|파일))*[^\s]*|[^\s]+", re.IGNORECASE)
SCREEN_WORD = re.compile(r"화면|스크린|모니터|프로젝터|슬라이드|자막|PPT|피피티", re.IGNORECASE)
# Places a picture can be sent other than the screen: "단톡방에 띄워 주세요" speaks to the congregation.
ELSEWHERE = re.compile(
    r"단톡|카톡|카카오|톡방|단체방|공지방|대화방|채팅|SNS|인스타|페이스북|페북|유튜브|게시판|밴드|홈페이지|블로그|카페"
    r"|휴대폰|핸드폰|스마트폰|휴대전화|폰|모바일|문자|메일|스토리|피드|프로필",
    re.IGNORECASE,
)
_PUNCT = "()（）[]［］【】〈〉《》<>{}\"'“”‘’「」『』.,!?~～〜…:;·"

# -- sentence ends ------------------------------------------------------------------------------------------
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")
DOTTED_DATE = re.compile(r"(\d{4}\s*\.\s*)?\d{1,2}\s*\.\s*\d{1,2}\s*\.?")
# A word ending like this finishes a statement: "…환영합니다", "…해 주세요", "…있다". Not 필요/중요 or a
# weekday stem (토요 기도회), and not 다 on its own ("둘 다").
_FINAL_ENDING = re.compile(r"(니다|[습입됩합십]니까|(?<![보마바])다|(?<![필중주수월화목금토일])요|죠|시오)$")
_TRAILING_MARKS = re.compile(r"[\s.!?…)\]}>\"'”’」』】］〉》☀-➿\U0001f300-\U0001faff]+$")
# Marks after a final ending that only add a tone: "…주세요~", "…바랍니다^^", "…해요ㅎㅎ", "…합니다 :)".
_TONE_MARKS = re.compile(r"(?:[~～〜^]+|[ㅎㅋㅠㅜ]{2,}|[:;]-?[)D(P]|[♡♥❤]+|[\s.!?…]+)+$")
_OPEN_TAIL = (",", "/", "·", "-", ":")


def ends_statement(line: str) -> bool:
    """Whether a line (or word) finishes a statement, so what follows starts a new one.

    Announcements often leave out the final period ("…준비 바랍니다", "…해 주세요"). A line that stops
    mid-sentence ("…공영주차장(시청, 도서관)을", "…가지고 오실 때") carries on into the next one, and so does
    a range ("15일(금)~").
    """
    core = _TRAILING_MARKS.sub("", line)
    if not core or core.endswith(_OPEN_TAIL):
        return False
    plain = _TONE_MARKS.sub("", core)
    if plain != core:  # "…주세요~": the ending decides, not the tilde
        core = _TRAILING_MARKS.sub("", plain)
        if not core or core.endswith(_OPEN_TAIL):
            return False
    elif core.endswith(("~", "～", "〜")):  # a full-width tilde (～, 〜) is a tilde too
        return False
    if core.split()[-1] == "다":  # "둘 다", "QR 두 개 다 띄워 주세요": all, not a sentence end
        return False
    return bool(_FINAL_ENDING.search(core))


def sentence_ends(line: str) -> list[re.Match[str]]:
    """Where a sentence ends inside a line: after . ! ? and a space, but not inside 2026. 12. 20."""
    dates = [(m.start(), m.end()) for m in DOTTED_DATE.finditer(line)]
    return [m for m in SENTENCE_END.finditer(line) if not any(s <= m.start() - 1 < e for s, e in dates)]


# -- what is asked ------------------------------------------------------------------------------------------
_DISPLAY_STEM = re.compile(r"띄[워어우울]")  # 띄울: only in "띄울 필요 없어요"
# "띄워 주세요", "띄워주시길 바랍니다", "띄워 줄래요?", "띄워 줄 수 있나요", "띄워줬으면", "띄워 놓아 주세요".
# The verb's own word and the two words after it are captured for _is_request.
DISPLAY_VERB = re.compile(r"띄[워어우](?:\s*(?:놓아|놔|두어|둬))?\s*(주\S*|줘\S*|줬\S*|줄\S*|준\S*)(?:\s+(\S+))?(?:\s+(\S+))?")
# "띄워서 광고해 주세요", "띄우고 광고는 생략해 주세요", "띄우기 부탁드립니다", "띄워 부탁드립니다".
DISPLAY_THEN_ASK = re.compile(
    r"띄(?:워서|우고|우기)(?=[\s.,!?]|$).*?(주세요|주시기|주십시오|주실|부탁|바랍니다)|띄[워어]\s*(?:부탁|요청)"
)
# Says what will happen or happened, asking nothing: "띄워 줄게요", "띄워 준대요", "띄워 줬습니다".
_PROMISE = re.compile(r"줄[게께]|준(대|답|다(?!면))|줍니다|줍시다|줬(어|습|다|던|는데)|주었(?!으면)|주셨(어|습|다|던|는데)"
                      r"|주니|주므로|주기(로|는|도|가|를|에|엔)$")
# "띄워 주기 때문에 …", "띄워 주기 위해 …": why or what for, not a request ("포스터 띄워주기" on its own is one).
_REASON = re.compile(r"때문|위해|위한|위하")
_ADNOMINAL_FORM = re.compile(r"주시?(는|던)|주신|주실|준|줄|주는")  # "띄워 주시는 …", "띄워 줄 …": describes what follows
_TO_SOMEONE = re.compile(r"(주시?는|주시?던|주신|주실|준|줄)(분|사람)")  # "띄워 주실분 구합니다"
# Not to show something: "QR은 안 띄워도 돼요", "포스터는 띄우지 마세요", "띄울 필요 없어요".
_REFUSAL = re.compile(r"띄우지\s*(?:않|말|마)|띄울\s*필요(?:는|가|도)?\s*없")
_NOT = re.compile(r"(?:^|\s)안\s*$")  # "안 띄워도 돼요": 안 just before the verb
NEGATIVE_KINDS = frozenset({"no-image", "no-qr", "refused"})
_ASKS_IF_ABLE = re.compile(r"있(나|을까|으세요|으신가|으실까|어요\?|어\?|으면|으시면|을지|습니까|겠|으시겠|을는지)")

# What is shown, read backwards from 띄워.
_AS_TEXT = re.compile(r"(텍스트|글|글자|글씨|문구|본문|내용|자막)(로|으로)(만|도|는)?")  # "텍스트로 띄워": no picture
_DEICTIC = re.compile(r"(이|그|저|요)(거|것|걸|게)(을|를|도|만|은|는|들)?|이걸|그걸|요걸")  # "이거 띄워 주세요": see around
_PLACE = re.compile(r"(.+?)(에다가|에다|에서|에도|에는|에만|에|으로도|로도|으로|로)")
_TIME_OR_PLACE = re.compile(r".+(에|에서|에다|에다가|에도|에는|에만|까지|부터|동안|때|때에|에서는|으로|로|로는|으로는|쯤|경)")
_POSITION = re.compile(r"(오른쪽|왼쪽|우측|좌측|아래|위|하단|상단|옆|구석|가운데|중앙|모서리|맨|우하단|좌하단|우상단|좌상단"
                       r"|한쪽|전체|가득|꽉|뒤|앞|밑|끝)(쪽)?")
_SKIP = re.compile(
    r"같이|함께|꼭|잘|좀|다|다시|또|계속|잠깐|잠시|미리|먼저|따로|각각|모두|전부|바로|반드시|항상|매주|그대로|한번|크게|작게"
    r"|이번|이번에도|이번주|오늘|내일|주일|한|두|세|네|하나|둘|셋|넷|개|장|번|\d+(개|장|번)?|.+(게|히)"
)
_ADDRESSEE = re.compile(r"(미디어\s*팀|방송\s*팀|영상\s*팀|자막\s*팀|PPT\s*팀|담당자?|.+님)(께서|께|이|가|은|는|에서)?")
_PARTICLE_END = re.compile(r"(을|를|이|가|은|는|도|만)$")
_COORD_END = re.compile(r"(와|과|랑|이랑|하고|및|,|/|&|\+)$")
_CONJUNCTION = {"및", "와", "과", "그리고", "또는", "&", "+", "/", "혹은"}
_ATTACHED_MOD = re.compile(r"첨부(한|된|해\s*드린|드린)|올린|보내\s*드린|보내드린|위|아래|하단|상단|맨\s*아래|아래쪽")
# A word that ties the place before it to its own verb: "단톡방에 올라온 포스터 띄워 주세요".
_ADNOMINAL_WORD = re.compile(r"(린|낸|된|던|한|든|쓴|온|운|있는|없는|하는|되는|오는|가는|보는|나온|담긴|적힌|찍힌|찍은|받은"
                             r"|만든|붙인|넣은|넣어둔|올려둔|올려진|보내준|보내온)$")
_SCREEN_PLACE = re.compile(r"(화면|스크린|모니터|프로젝터|슬라이드|PPT|피피티)\S*(에|에다|에다가|에도|에는|으로|로)(?!\S)",
                           re.IGNORECASE)
_REFERENCE_ONLY = re.compile(r"참고(용|로만|만)")  # "포스터는 참고용입니다": not something to borrow

# Words to the team around a note.
_TO_TEAM = re.compile(
    r"(미디어|방송|영상|자막|음향|PPT|피피티)\s*팀\s*(여러분|분들|님)?\s*(께|에게)?\s*(수고|감사|고맙|부탁|확인)|수고(하|많|해)",
    re.IGNORECASE,
)
_THANKS_ONLY = re.compile(r"((정말|늘|항상|미리|모두|다들|너무|매번|많이|진심으로)\s*)*(감사|고맙|부탁)\S*")
_ATTACHED = re.compile(
    r"첨부(했|합|해\s*드|드|해\s*(놨|놓았|뒀|두었)|하였|한\s*(거|것)|된\s*(거|것))"
    r"|넣어\s*(두었|뒀|놓았|놨|드렸|드립)|올렸|보냈|(올려|보내)\s*드렸"
)
_LOCATION_TALK = re.compile(r"(아래|하단|밑|위|상단|맨\s*(아래|밑|위)|끝)\s*(에|쪽|에도)?\s*(있|넣|첨부|붙|두었|뒀|올렸|올려\s*(두|놓))")
_ASKS_CONGREGATION = re.compile(
    r"(신청|등록|접수|참여|참석|문의|입금|제출|작성|스캔|접속)\S*\s*(해\s*)?(주세요|주시기|바랍니다|하세요|부탁)"
    rf"|({_QR_WORD}|링크)\S*\s*(로|으로)\s*(신청|등록|접수|참여)",
    re.IGNORECASE,
)
_CONNECTIVE = re.compile(r"(시고|시며|시면|셔서|하고|하며|하면|해서|해야|되고|되며|되면|돼서|있고|있으며|있으면|없고|없으며"
                         r"|없으면|는데|지만|으니|으며|으면|니까|으므로|므로)$")
_LIST_MARK = re.compile(r"^\s*([-*•·▪◦](?=\s|[가-힣A-Za-z0-9(\[<\"'])|\d+[.)](?=\s|[가-힣])(?!\s*\d))\s*")
_OPENERS, _CLOSERS = "(（[［【〈《<", ")）]］】〉》>"
BRACKETED = re.compile(r"[(（\[［【〈《<]([^()（）\[\]［］【】〈〉《》<>]*)[)）\]］】〉》>]")
_TITLE_SEP = re.compile(r"\s*(?:[-–—/|:：※→▶☞➡]|=>)+\s*")


@dataclass
class Notes:
    """A line with its notes taken out."""

    text: str  # what stays on the slide ("" when nothing does)
    kinds: set[str] = field(default_factory=set)  # "image", "qr", or "text" (show the words, not a picture)
    removed: list[str] = field(default_factory=list)  # the notes and words to the team, as written
    partial: bool = False  # a note was cut off a sentence that carries on before it


def find_notes(line: str, context: str = "") -> Notes:
    """The line without its notes to the people running the slides, and what they ask to show.

    context is the line before: a bare "띄워 주세요" on a line of its own shows what that line names.
    A line with no note comes back unchanged.
    """
    if not _DISPLAY_STEM.search(line):
        return Notes(line)
    kinds: set[str] = set()
    removed: list[str] = []
    outside = BRACKETED.sub(" ", line)

    def aside(m: re.Match[str]) -> str:
        found = note_kinds(m.group(1), (outside, context))
        if not found:
            return m.group(0)
        kinds.update(found)
        removed.append(m.group(0))
        return " "

    rest = BRACKETED.sub(aside, line)
    mark = _LIST_MARK.match(rest)
    prefix = mark.group(0) if mark else ""
    pieces = _pieces(rest[len(prefix) :])
    is_note = [False] * len(pieces)
    asked: list[set[str]] = []
    for k, piece in enumerate(pieces):
        neighbours = (pieces[k - 1] if k else "", pieces[k + 1] if k + 1 < len(pieces) else "", context)
        found = note_kinds(_unseparated(piece), neighbours)
        asked.append(found)
        if found:
            kinds.update(found)
            is_note[k] = True
    for k in range(len(pieces) - 1, 0, -1):  # "포스터, QR코드 띄워 주세요": the words before the comma go too
        if is_note[k] and not is_note[k - 1] and _only_names_something(pieces[k - 1]):
            is_note[k - 1] = True
            named = mention_kinds(pieces[k - 1], reference=True)
            kinds.update(refused(named) if asked[k] <= NEGATIVE_KINDS else named)
    if not kinds:
        return Notes(line)
    for k, piece in enumerate(pieces):
        if not is_note[k] and operator_talk(piece, same_line=True):
            is_note[k] = True
    partial = any(is_note[k] and not is_note[k - 1] and _dangles(pieces[k - 1]) for k in range(1, len(pieces)))
    removed += [_unseparated(p) for p, gone in zip(pieces, is_note) if gone]
    text = tidy(prefix, [p for p, gone in zip(pieces, is_note) if not gone])
    return Notes(text, kinds, removed, partial and bool(text))


def without_team_talk(line: str) -> Notes:
    """A line next to a note without what it says to the team about the attachment ("포스터 첨부했습니다")."""
    mark = _LIST_MARK.match(line)
    prefix = mark.group(0) if mark else ""
    pieces = _pieces(line[len(prefix) :])
    gone = [operator_talk(p, same_line=False) for p in pieces]
    if not any(gone):
        return Notes(line)
    return Notes(tidy(prefix, [p for p, g in zip(pieces, gone) if not g]), set(),
                 [_unseparated(p) for p, g in zip(pieces, gone) if g])


def note_kinds(text: str, neighbours: tuple[str, ...] = ()) -> set[str]:
    """What one piece of text asks the team to show: {"image"}, {"qr"}, both, {"text"}, or nothing; or not
    to show: {"no-image"}, {"no-qr"}, or {"refused"} when it doesn't say what.

    The thing shown is the word nearest before 띄워 that names one ("포스터 말고 QR코드만 띄워 주세요": the
    QR code). A request that names nothing ("띄워 주세요", "화면에 띄워 주세요") shows what the first of its
    neighbours names, else (when it says the screen) the item's picture. One that names something else
    ("풍선을 하늘에 띄워 주세요", "신청서를 띄우고 작성해 주세요") is not a note.
    """
    words = URL.sub(" ", text)
    kinds: set[str] = set()
    start = 0
    for m in _DISPLAY_STEM.finditer(words):
        at = m.start()
        if at < start:
            continue
        verb = DISPLAY_VERB.match(words, at)
        end = verb.end(1) if verb else m.end()
        negated = _NOT.search(words[start:at])
        if negated or _REFUSAL.match(words, at):  # "QR은 안 띄워도 돼요"
            before = words[start : start + negated.start()] if negated else words[start:at]
            if not _shown_elsewhere(before):
                named = _object_kinds(before)
                if named is None:
                    named = next((k for k in (mention_kinds(n, reference=True) for n in neighbours if n) if k), set())
                kinds |= refused(named)
            start = end
            continue
        if not _is_request(words[at:]) or _shown_elsewhere(words[start:at]):
            start = end
            continue
        named = _object_kinds(words[start:at])
        if named is None:  # nothing named: what the sentence around it names
            named = next((k for k in (mention_kinds(n) for n in neighbours if n) if k), set())
            if not named and _SCREEN_PLACE.search(words[start:at]):
                named = {"image"}
        kinds |= named
        start = end
    return kinds


def mention_kinds(sentence: str, reference: bool = False) -> set[str]:
    """What a sentence names to show, read from its end: "포스터 첨부했습니다" a picture, "QR코드는 맨 아래에
    있어요" a QR code, "포스터와 QR코드 첨부했습니다" both. Nothing from "포스터는 참고용입니다", unless
    reference: what a note not to show something leaves off ("포스터는 참고용입니다. 안 띄워도 돼요")."""
    if _REFERENCE_ONLY.search(sentence) and not reference:
        return set()
    words = _words(URL.sub(" ", sentence))
    for k in range(len(words) - 1, -1, -1):
        if ends_statement(words[k]):
            continue
        named = _named_kinds(words, k)
        if named:
            return named
    return set()


def refused(named: set[str]) -> set[str]:
    """What a note not to show the things named asks: {"no-image"} for a picture, {"no-qr"} for a QR code,
    {"refused"} when it names neither."""
    out = {"no-image" for k in named if k == "image"} | {"no-qr" for k in named if k == "qr"}
    return out or {"refused"}


def operator_talk(piece: str, same_line: bool) -> bool:
    """Whether a piece of a card speaks to the media team: "미디어팀 수고 많으십니다!", "포스터 첨부했습니다",
    "QR코드는 맨 아래에 있어요", "포스터는 참고용입니다", and on a note's own line "감사합니다!".

    Not when it sends something somewhere ("신청서 파일은 단톡방으로 보내드렸습니다") or asks the congregation
    to act ("QR코드가 아래에 있으니 신청해 주세요").
    """
    core = _unseparated(piece).strip(_PUNCT + " ")
    if not core:
        return False
    if _TO_TEAM.search(core):
        return True
    if same_line and _THANKS_ONLY.fullmatch(core.rstrip(_PUNCT + "^ㅎㅋ♡♥ ")):
        return True
    if ELSEWHERE.search(core) or _ASKS_CONGREGATION.search(core):
        return False
    names = bool(QR_WORD.search(core) or PICTURE_NOUN.search(core) or LINK_NOUN.search(core)
                 or ATTACHMENT_NOUN.search(core))
    return bool(_ATTACHED.search(core) and (names or "첨부" in core)) or (
        names and bool(_LOCATION_TALK.search(core) or _REFERENCE_ONLY.search(core))
    )


def title_notes(title: str) -> tuple[str, set[str], list[str]]:
    """A ● title without a note written after it, what the note asks, and the note:
    "성경 읽기표 (이미지를 띄워주세요)", "성탄 발표회 - 포스터 / QR 띄워주세요", "성탄 발표회 포스터 띄워주세요"."""
    if not _DISPLAY_STEM.search(title):
        return title, set(), []
    kinds: set[str] = set()
    removed: list[str] = []
    outside = BRACKETED.sub(" ", title)

    def aside(m: re.Match[str]) -> str:
        found = note_kinds(m.group(1), (outside,))
        if not found:
            return m.group(0)
        kinds.update(found)
        removed.append(m.group(0))
        return " "

    rest = _squeeze(BRACKETED.sub(aside, title))
    seps = list(_TITLE_SEP.finditer(rest))
    cut = None
    if seps and (found := note_kinds(rest[seps[-1].end() :], (rest[: seps[-1].start()],))):
        kinds |= found
        cut = len(seps) - 1
        while cut > 0:  # "- 포스터 / QR 띄워주세요": the part before is still the note's
            extra = rest[seps[cut - 1].end() : seps[cut].start()]
            if _only_names_something(extra):
                named = mention_kinds(extra, reference=True)
                kinds |= refused(named) if found <= NEGATIVE_KINDS else named
            elif found := note_kinds(extra, ()):
                kinds |= found
            else:
                break
            cut -= 1
    if cut is not None:
        removed.append(rest[seps[cut].start() :].strip())
        rest = rest[: seps[cut].start()]
    elif (at := _note_start(rest)) is not None and rest[:at].strip():  # "성탄 발표회 포스터 띄워주세요"
        found = note_kinds(rest[at:], ())
        if found:
            kinds |= found
            removed.append(rest[at:].strip())
            rest = rest[:at]
    rest = _squeeze(rest).strip(" -–—/|:：")
    return (rest, kinds, removed) if rest else (title, set(), [])


def join_broken_notes(lines: list[str]) -> list[str]:
    """Source lines, with a note broken over two or three lines put back on one:
    "(QR코드는 오른쪽 아래에" / "띄워 주세요)", "QR코드를 화면에" / "띄워 주세요."."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        joined, end = lines[i], None
        for j in range(i + 1, min(i + 3, len(lines))):
            nxt = lines[j].strip()
            if not nxt or not (_unclosed(joined) or (not ends_statement(joined) and nxt.startswith("띄"))):
                break
            joined = joined.rstrip() + " " + nxt
            if not _unclosed(joined) and find_notes(joined).kinds:
                end = j
                break
        if end is None:
            out.append(lines[i])
            i += 1
        else:
            out.append(joined)
            i = end + 1
    return out


def display_request(line: str) -> str:
    """"image" if the line holds a note asking to show the item's picture, else "qr" if one asks for its
    QR code, else ""."""
    kinds = find_notes(line).kinds
    return "image" if "image" in kinds else "qr" if "qr" in kinds else ""


# -- helpers --------------------------------------------------------------------------------------------------
def _is_request(tail: str) -> bool:
    """Whether the 띄우다 at the start of tail asks someone to show something."""
    verb = DISPLAY_VERB.match(tail)
    if not verb:
        return bool(DISPLAY_THEN_ASK.match(tail))
    # The words as written, but for the punctuation around them; a question mark is kept ("있어요?" asks).
    word, nxt, after = (_asked(verb.group(k) or "") for k in (1, 2, 3))
    bare = _bare(word)
    if _PROMISE.match(bare) or _TO_SOMEONE.fullmatch(bare):
        return False  # "띄워 줄게요", "띄워 줬습니다", "띄워 주실분 구합니다"
    if bare == "주기" and _REASON.match(nxt):
        return False  # "띄워 주기 때문에"
    if able := re.match(r"(?:줄|주실)(수(?:도|는|가)?)(.*)", word):  # "띄워 줄수있나요?", "띄워 줄수 있나요?"
        word, nxt, after = "줄", able.group(1), able.group(2) or nxt
    if not _ADNOMINAL_FORM.fullmatch(_bare(word)):
        return True  # "띄워 주세요", "띄워주시길", "띄워 줄래요?", "띄워 준다면"
    if re.fullmatch(r"수(도|는|가)?", nxt):  # "띄워 줄 수 있나요?" asks; "띄워 줄 수 있는 분" describes someone
        return bool(_ASKS_IF_ABLE.match(after))
    if re.match(r"수(도)?있", nxt):  # "띄워 줄 수있나요?"
        return bool(_ASKS_IF_ABLE.search(nxt))
    if re.match(r"(거|것|걸|게)", nxt):
        if _bare(word) in ("주실", "주시는", "주신"):  # "띄워 주실 거죠?", "띄워 주시는 거 부탁드려요"
            return True
        return bool(re.match(r"거(죠|지요|지\?)", nxt) or re.match(r"부탁|바랍|요청", after))  # not "띄워 줄 거예요"
    return False  # "화면에 띄워 주시는 QR코드로 신청해 주세요", "띄워 줄 분을 찾습니다"


def _shown_elsewhere(before: str) -> bool:
    """Whether the words before 띄워 send it somewhere other than the screen: "단톡방에도 …", "인스타 스토리에 …",
    "휴대폰 화면에 …". A place tied to another verb ("단톡방에 올라온 포스터 …") does not count."""
    raw = before.split()
    words = [_bare(w) for w in raw]
    for k in range(len(words) - 1, -1, -1):
        word = words[k]
        if not word:
            continue
        if k < len(words) - 1 and (ends_statement(raw[k]) or raw[k].endswith((".", "!", "?"))):
            break  # an earlier sentence
        if _is_adnominal(word):
            return False
        place = _PLACE.fullmatch(word)
        if not place:
            continue
        owner = re.sub(r"의$", "", words[k - 1]) if k else ""
        if ELSEWHERE.search(place.group(1)) or (owner and ELSEWHERE.search(owner) and not _PLACE.fullmatch(owner)
                                               and not _is_adnominal(owner)):
            return True
        if SCREEN_WORD.search(place.group(1)):
            return False
    return False


def _object_kinds(before: str) -> set[str] | None:
    """What the words before 띄워 name as the thing to show; set() when it is something else, None when
    they name nothing ("화면에 크게 띄워 주세요")."""
    words = _words(before)
    after_place = False
    for k in range(len(words) - 1, -1, -1):
        word = words[k]
        if _AS_TEXT.fullmatch(word):
            return {"text"}
        named = _named_kinds(words, k)
        if named is not None:
            return named
        if _DEICTIC.fullmatch(word):
            return None
        place = bool(_TIME_OR_PLACE.fullmatch(word) or _POSITION.fullmatch(word))
        if place or _SKIP.fullmatch(word) or _ADDRESSEE.fullmatch(word) or _is_adnominal(word):
            after_place = after_place or place
            continue
        if after_place and not _PARTICLE_END.search(word):
            continue  # "화면 오른쪽에", "광고 시간에": a noun before a place word belongs to it
        return set()
    return None


def _named_kinds(words: list[str], k: int) -> set[str] | None:
    """What words[k] names to show, with the names joined to it before ("포스터와 QR코드"), or None."""
    head = _word_kinds(words[k])
    if head is None:
        return None
    kinds = set(head)
    j = k - 1
    while j >= 0:
        if words[j] in _CONJUNCTION:
            j -= 1
            continue
        if not _COORD_END.search(words[j]) and (j + 1 >= len(words) or words[j + 1] not in _CONJUNCTION):
            break
        more = _word_kinds(_COORD_END.sub("", words[j]) or words[j])
        if more is None:
            break
        kinds |= more
        j -= 1
    return kinds


def _word_kinds(word: str) -> set[str] | None:
    """What one word names to show: {"qr"} ("QR코드를", "신청링크"), {"image"} ("포스터", "첨부파일"), both
    ("포스터/QR"), or None. In a word that names two things the last one counts ("포스터QR": its QR code)."""
    core = QR_PICTURE.sub(" QR ", word)
    found = sorted(
        (m.start(), kind)
        for rx, kind in ((QR_WORD, "qr"), (LINK_NOUN, "qr"), (PICTURE_NOUN, "image"), (ATTACHMENT_NOUN, "image"))
        for m in rx.finditer(core)
    )
    if not found:
        return None
    if re.search(r"[/&+·,]", core):
        return {kind for _, kind in found}
    return {found[-1][1]}


def _note_start(text: str) -> int | None:
    """Where the first note in text starts: at the words naming what to show, else at 띄워."""
    for m in _DISPLAY_STEM.finditer(text):
        negated = _NOT.search(text[: m.start()])
        at = negated.start() if negated else m.start()
        if not (negated or _REFUSAL.match(text, m.start()) or _is_request(text[m.start() :])) or _shown_elsewhere(
            text[:at]
        ):
            continue
        spans = [(w.start(), w.end()) for w in _WORD.finditer(text[:at])]
        start, named = at, False
        for k in range(len(spans) - 1, -1, -1):
            word = _bare(text[spans[k][0] : spans[k][1]])
            if _word_kinds(word) is not None or _ATTACHED_MOD.fullmatch(word) or word in _CONJUNCTION:
                start, named = spans[k][0], True
            elif named:
                break
        return start
    return None


def _pieces(text: str) -> list[str]:
    """A line cut where a note can end or start: after a sentence, after a word that ends a statement, a
    comma or a connective ending ("…신청해 주시고"), and before " / ", " | " and " - "."""
    cuts = {m.start() for m in sentence_ends(text)}
    for m in re.finditer(r"\S+(?=\s)", text):
        word = m.group()
        if ends_statement(word) or word.endswith((",", ".", "!", "?", "。")) or _CONNECTIVE.search(_bare(word)):
            cuts.add(m.end())
    cuts.update(m.start() for m in re.finditer(r"\s(?:[/|→]|[-–—])\s", text))
    out, start = [], 0
    for cut in sorted(cuts) + [len(text)]:
        piece = text[start:cut]
        if piece.strip():
            out.append(piece.strip())
        start = cut
    return out


def tidy(prefix: str, pieces: list[str]) -> str:
    """What is left of a line once its notes are out, without stray separators, empty brackets or a space
    before punctuation; "" when no word is left ("📌", "※", "-")."""
    text = " ".join(p.strip() for p in pieces if p.strip())
    text = re.sub(r"^(?:[/|·:,→–—]\s*|-\s+)", "", text)
    text = re.sub(r"\s*(?:[,/|·:→]|[–—]|\s-)$", "", text)
    text = re.sub(r"[(（\[［【〈《<]\s*[)）\]］】〉》>]", "", text)
    text = re.sub(r"\s+([.,!?…)）\]］】〉》>])", r"\1", text)
    text = re.sub(r"([(（\[［【〈《<])\s+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if not re.search(r"[0-9A-Za-z가-힣]", text):
        return ""
    return prefix + text


def _only_names_something(piece: str) -> bool:
    """Whether a piece only names things to show: "포스터,", "첨부한 포스터와", "포스터 /"."""
    words = _words(_unseparated(piece))
    return bool(words) and all(
        w in _CONJUNCTION or _ATTACHED_MOD.fullmatch(w) or _word_kinds(_COORD_END.sub("", w) or w) is not None
        for w in words
    ) and any(_word_kinds(_COORD_END.sub("", w) or w) is not None for w in words)


def _dangles(piece: str) -> bool:
    """Whether a piece ends mid-sentence on a connective ending ("…신청해 주시고")."""
    words = piece.split()
    return bool(words) and bool(_CONNECTIVE.search(_bare(words[-1])))


def _unseparated(piece: str) -> str:
    return re.sub(r"^(?:[/|→]|[-–—])\s+", "", piece.strip())


def _bare(word: str) -> str:
    return word.strip(_PUNCT)


def _asked(word: str) -> str:
    """A word without the punctuation around it, but for a question mark after it: "있어요?)" → "있어요?"."""
    return re.sub(r"\?+", "?", word.strip(_PUNCT.replace("?", "")).lstrip("?"))


def _words(text: str) -> list[str]:
    """The words of text without the punctuation around them, a spaced QR code's name as one word."""
    return [w for w in (_bare(m.group(0)) for m in _WORD.finditer(text)) if w]


def _is_adnominal(word: str) -> bool:
    """A verb's form that describes the noun after it: "올린", "올라온", "있는", "첨부한"."""
    return bool(_ADNOMINAL_WORD.search(word)) and not (
        PICTURE_NOUN.search(word) or QR_WORD.search(word) or SCREEN_WORD.search(word) or ELSEWHERE.search(word)
        or LINK_NOUN.search(word)
    )


def _unclosed(text: str) -> bool:
    return sum(text.count(c) for c in _OPENERS) > sum(text.count(c) for c in _CLOSERS)


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


__all__ = [
    "ATTACHMENT_NOUN",
    "BRACKETED",
    "DISPLAY_VERB",
    "DOTTED_DATE",
    "ELSEWHERE",
    "LINK_NOUN",
    "Notes",
    "PICTURE_NOUN",
    "QR_HINT",
    "QR_PATTERN",
    "QR_PICTURE",
    "QR_WORD",
    "SCREEN_WORD",
    "SENTENCE_END",
    "URL",
    "display_request",
    "ends_statement",
    "find_notes",
    "join_broken_notes",
    "mention_kinds",
    "note_kinds",
    "operator_talk",
    "sentence_ends",
    "tidy",
    "title_notes",
    "without_team_talk",
]
