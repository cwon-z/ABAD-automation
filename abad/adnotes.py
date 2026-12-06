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
    r"|휴대폰|핸드폰|스마트폰|휴대전화|폰|모바일|문자|메일|스토리|피드|프로필"
    # a small group's chat room ("목장방에", "셀방으로"; not "구역 방문"), and "톡으로"
    r"|(목장|셀|구역|순모임|소그룹|부서|교구|가족)\s*방(?=$|[에으이은는도의,.!?)\s])|톡(으로|에다|에)",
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
# One mark at a time (a laugh as one atomic run): a quantifier inside the repeat would make a long run of
# marks that is not at the end ("1부 찬양 .......... 오후 7시") take exponential time.
_TONE_MARKS = re.compile(r"(?:[~～〜^♡♥❤\s.!?…]|(?>[ㅎㅋㅠㅜ]{2,})|[:;]-?[)D(P])+$")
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
# Says what will happen or happened, asking nothing: "띄워 줄게요", "띄워 준대요", "띄워 줬습니다",
# "띄워 주시기로 했습니다", "띄워 주신대요", "띄워 주려고 해요". ("띄워 주시기를 바랍니다" asks.)
_PROMISE = re.compile(r"줄[게께]|준(대|답|다(?!면))|줍니다|줍시다|줬(어|습|다|던|는데)|주었(?!으면)|주셨(어|습|다|던|는데)"
                      r"|주니|주므로|주시?기(로|는|도|가|에|엔)$|주신(대|답)|주려(고|구|는)?$|주려(고|구)")
# "띄워 주기 때문에 …", "띄워 주기 위해 …": why or what for, not a request ("포스터 띄워주기" on its own is one).
_REASON = re.compile(r"때문|위해|위한|위하")
_ADNOMINAL_FORM = re.compile(r"주시?(는|던)|주신|주실|준|줄|주는")  # "띄워 주시는 …", "띄워 줄 …": describes what follows
_TO_SOMEONE = re.compile(r"(주시?는|주시?던|주신|주실|준|줄)(분|사람)")  # "띄워 주실분 구합니다"
# "…지 않으면", "…지 않을 경우", "…지 않는다면": what happens if it is not shown.
_IF_NOT = r"(?:으시|으)면|(?:으실|을)\s*경우|(?:으신|는)다면"
# Not to show something: "QR은 안 띄워도 돼요", "포스터는 띄우지 마세요", "띄울 필요 없어요", "띄워 주지 마세요",
# "띄워 주시지 않아도 됩니다", "띄워 줄 필요 없어요", "띄우실 필요 없습니다", "띄우면 안 돼요"; not "띄우지 않으면".
_REFUSAL = re.compile(rf"띄(?:우|워\s*주)(?:시)?지\s*(?:않(?!{_IF_NOT})|말|마)"
                      r"|띄(?:울|우실|워\s*줄|워\s*주실)\s*필요(?:는|가|도)?\s*없|띄우(?:시)?면\s*안\s*(?:되|돼|됩)")
_NOT = re.compile(r"(?:^|\s)안\s*$")  # "안 띄워도 돼요": 안 just before the verb
# What happens if it is not shown: "안 띄우면 신청을 못 해요", "띄워 주지 않으시면 신청이 어려워요", "띄우지 않을
# 경우 …", "안 띄우면 안 돼요" ask for it; "안 띄우면 좋겠어요", "띄우지 않으면 됩니다", "띄우지 않으면 안 될까요?"
# (_WISH: a wish, or leave asked) ask not to show it.
_IF_SHOWN = re.compile(r"띄(?:우(?:시)?면|(?:울|우실)\s*경우|우신다면|워\s*주(?:시)?면|워\s*(?:줄|주실)\s*경우"
                       r"|워\s*(?:준|주신)다면)")  # after 안
_IF_NOT_SHOWN = re.compile(rf"띄(?:우|워\s*주)(?:시)?지\s*않(?:{_IF_NOT})")
_WISH = re.compile(r"\s*(?:(?:더|훨씬|정말|너무|참|좀|오히려|차라리|그게|그편이)\s*)*"
                   r"(?:좋|감사|고맙|되|될|돼|됩|괜찮|다행|어떨|어때|나을|낫|안\s*(?:될까|되나|될지|될는지|되는지))")
NEGATIVE_KINDS = frozenset({"no-image", "no-qr", "refused"})
_ASKS_IF_ABLE = re.compile(r"있(나|을까|으세요|으신가|으실까|어요\?|어\?|으면|으시면|을지|습니까|겠|으시겠|을는지)")

# What is shown, read backwards from 띄워.
# "텍스트로 띄워", "글만 띄워", "텍스트 슬라이드로 띄워": the words, no picture.
_AS_TEXT = re.compile(r"(텍스트|글|글자|글씨|문구|본문|내용|자막)(로|으로)(만|도|는)?|(텍스트|글|글자|글씨|문구|본문|내용)만"
                      r"|(텍스트|글자|글씨|문구)\s*(슬라이드|화면|장표|페이지)(로|으로)(만|도|는)?")
_DEICTIC = re.compile(r"(이|그|저|요)(거|것|걸|게)(을|를|도|만|은|는|들)?|이걸|그걸|요걸")  # "이거 띄워 주세요": see around
_PLACE = re.compile(r"(.+?)(에다가|에다|에서|에도|에는|에만|에|으로도|로도|으로|로)")
# "서로" and "스스로" end in 로 but are people, not a direction: "외로울 때도 서로 띄워 주세요" is not a note
_TIME_OR_PLACE = re.compile(r"(?!(?:서로|스스로)$).+(에|에서|에다|에다가|에도|에는|에만|까지|까지만|까지는|부터|부터는|동안|때|때에"
                            r"|때도|에서는|으로|로|로는|으로는|쯤|경|마다)")
_POSITION = re.compile(r"(오른쪽|왼쪽|우측|좌측|아래|위|하단|상단|옆|구석|가운데|중앙|모서리|맨|우하단|좌하단|우상단|좌상단"
                       r"|한쪽|전체|가득|꽉|뒤|앞|밑|끝)(쪽)?")
_SKIP = re.compile(
    r"같이|함께|꼭|잘|좀|다|다시|또|계속|잠깐|잠시|미리|먼저|따로|각각|모두|전부|바로|반드시|항상|매주|그대로|한번|크게|작게"
    r"|이번|이번에도|이번주|오늘|내일|주일|한|두|세|네|하나|둘|셋|넷|개|장|번|\d+(개|장|번)?|.+(게|히|게끔|도록)"
    # how much, in what order, from when: "QR코드 좀 더 크게", "일단", "QR코드는 이제 안 띄워도", "이번 주는"
    r"|더|조금|조금만|약간|살짝|일단|우선|쭉|죽|무조건|되도록|가급적|최대한|오래|오래오래|이제|이제는|굳이|아직|아직은"
    r"|이상|더이상|제발|부디|꼭좀|좀더|주는|주엔|번엔|번에는|이번엔|처음|처음부터|마지막|마지막으로|끝"
    # how many: "하나만", "두 장만", "한 장씩"; and "스캔할 수 있도록", "보일 수 있게"
    r"|(\d+|한|두|세|네|다섯|하나|둘|셋|넷)?(개|장|번|가지|컷|페이지)?(만|씩|정도|다|도)|수|.+(할|될|볼|일)"
    r"|해서|하셔서"  # "QR코드는 크게 해서 띄워 주세요"
    # for how long: "이번 주만", "3주간", "한 달 동안만", "2주씩"
    r"|(\d+|한|두|세|네|이번|다음)?(주|주일|달|개월|일|시간|분)(만|간|동안|동안만|씩)"
)
# A time word on its own, which takes the nouns before it: "광고 시간 동안", "광고하는 동안", "광고 순서 때".
_DURING = re.compile(r"동안|동안에|동안은|내내|중|중에|중에는|때|때는|때만|때도|전|후|이후|직전|직후|사이|끝나고|마치고|끝나면|마치면")
_ADDRESSEE = re.compile(r"(미디어\s*팀|방송\s*팀|영상\s*팀|자막\s*팀|PPT\s*팀|담당자?|.+님들?)(께서|께|이|가|은|는|에서)?")
# "첨부한 거", "아래 올려 드린 것", "첨부해 드린 자료": the attachment, whatever it is.
_ATTACHED_THING = re.compile(r"(거|것|걸|자료)(을|를|도|만|은|는)?")
_ATTACHED_BY = re.compile(r"(첨부(한|된|해\s*드린|해\s*둔|해\s*놓은|해\s*놨던)|올린|올려\s*드린|보내\s*드린|보내드린|보낸)$")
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
    r"(미디어|방송|영상|자막|음향|PPT|피피티)\s*팀\s*(여러분|분들|님)?\s*(께|에게)?\s*((오늘도|늘|항상|정말|매번|매주)\s*)*"
    r"(수고|감사|고맙|고마[워웠]|부탁|확인|고생|안녕)"
    r"|(미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실)\s*(에|에게|께)\s*(부탁|요청)\s*드"  # "방송실에 부탁드립니다"
    # thanks that are all the piece says: not a sentence about someone's work ("함께 수고해 주실 봉사자를 모집합니다"),
    # and a greeting, not thanks for an event ("다들 고생 많았습니다!", "정말 수고하셨습니다": the congregation's)
    r"|^((오늘도|늘|항상|정말|매번|매주|다들|모두)\s*)*(수고|고생)\s*(가\s*)?"
    r"(많으세|많으십|많습니|많아요|하세요|하십니|해요|해\s*주세요|하셔요)\S*$",
    re.IGNORECASE,
)
_TEAM_NAME = re.compile(r"(미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실)", re.IGNORECASE)
_THANKS_ONLY = re.compile(r"((정말|늘|항상|미리|모두|다들|너무|매번|많이|진심으로)\s*)*(감사|고맙|고마[워웠]|부탁)\S*")
_ATTACHED = re.compile(
    r"첨부(했|합|해\s*드|드|해\s*(놨|놓았|뒀|두었)|하였|한\s*(거|것)|된\s*(거|것))"
    r"|넣어\s*(두었|뒀|놓았|놨|드렸|드립)|올렸|보냈|(올려|보내)\s*드렸"
)
# What was just done with the file, said on a note's own line: "포스터 올려 두었으니 띄워 주세요", "포스터
# 보내드려요 띄워주세요". On a line of their own these tell the congregation what they will be sent or where
# something is ("안내 링크는 신청하신 분들께 보내 드립니다", "단체 사진은 청년부실에 올려 두었습니다").
_JUST_SENT = re.compile(r"올려\s*(두었|뒀|놓았|놨)|보내\s*드(려요|려용|립니다)")
_HERE_NOW = re.compile(r"같이|함께|여기|지금|방금|이렇게|다시|미리|먼저|따로")
_LOCATION_TALK = re.compile(r"(아래|하단|밑|위|상단|맨\s*(아래|밑|위)|끝)\s*(에|쪽|에도)?\s*(있|넣|첨부|붙|두었|뒀|올렸|올려\s*(두|놓))")
# A clause before 띄워 that checks the file or says it is there: "포스터 확인하시고", "QR코드도 있으니".
_FILE_VERB = re.compile(r"확인|(?:^|\s)있\S*$")
_ASKS_CONGREGATION = re.compile(
    r"(신청|등록|접수|참여|참석|문의|입금|제출|작성|스캔|접속)\S*\s*(해\s*)?(주세요|주시기|바랍니다|하세요|부탁)"
    rf"|({_QR_WORD}|링크)\S*\s*(로|으로)\s*(신청|등록|접수|참여)",
    re.IGNORECASE,
)
_CONNECTIVE = re.compile(r"(시고|시며|시면|셔서|하고|하며|하면|해서|해야|되고|되며|되면|돼서|있고|있으며|있으면|없고|없으며"
                         r"|없으면|는데|(?<!까)지만|으니|으며|으면|니까|으므로|므로)$")  # not "20일까지만": only until
# The end of a clause that leads into 띄워: "첨부했으니", "있는데", "확인하시고", "올렸고".
_CLAUSE_END = re.compile(rf"{_CONNECTIVE.pattern}|[었았였했렸뒀놨]고$")
# The request's own 면 ("띄워 주시면 됩니다", "띄워줬으면 좋겠습니다", "안 띄우면 안 돼요", "띄워 주지 않으면 신청을
# 못 해요"): the note goes on.
_SHOW_IF_END = re.compile(rf"띄(?:[워어](?:\s*(?:놓아|놔|두어|둬))?\s*(?:주|줘|줬)\S*|우(?:시)?면)$|{_IF_NOT_SHOWN.pattern}$")
# Said to the team before a note on its line: "가능하면", "번거로우시겠지만", "미디어팀 죄송하지만", "방송실 →".
_OPENER = re.compile(r"((미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실)(\s*(여러분|님|분들))?\S*\s+)?"
                     r"(혹시\s*)?(가능|괜찮|번거로|바쁘|죄송|실례)\S*"
                     r"|(미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실)(\s*(여러분|님|분들))?\S*", re.IGNORECASE)
# Sorry for sending the card late or in a hurry, to the team on a note's line: "늦게 보내 드려 죄송합니다",
# "포스터 급하게 부탁드려 죄송해요"; nothing but the file is named before it. Not an apology to the congregation
# ("결과 발표가 늦어져 죄송합니다", "늦게 공지해 드려 죄송합니다", "신청서를 늦게 보내 드려 죄송합니다").
_SORRY_FOR_CARD = re.compile(
    r"((미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실)\S*\s+)?(\S*(포스터|이미지|사진|QR|큐알|링크|자료|파일|광고|원고)\S*\s+)*"
    r"((너무|많이|조금)\s+)?(늦게|급하게|급히|갑자기|촉박하게)\s*(보내|보냈|전달|첨부|올려|올렸|부탁|요청)\S*(\s+드\S*)?"
    r"\s+(\S+\s+)?(죄송|미안)",
    re.IGNORECASE,
)
# What a note shows instead of, or leaves out: "포스터 말고요, QR코드만 띄워 주세요", "QR 없이 띄워 주세요".
_INSTEAD = re.compile(r"\s*(말고|대신|대신에|빼고|말구|아니고|없이|제외하고)요?$")
_INSTEAD_OF = re.compile(rf"((?:{_QR_WORD})\s*코드|\S+?)\s*(?:말고|대신에?|빼고|말구|아니고|없이|제외하고)요?(?=[\s,]|$)",
                         re.IGNORECASE)  # not "포스터 말고도", "QR 없이도"
_LEFT_OUT = re.compile(r"말고|대신|빼고|말구|아니고|없이|제외하고")  # checked first: _INSTEAD_OF is slow on a long word
# A detail line ("- 일시: 12월 24일(목) 저녁 7시 포스터 띄워 주세요", "신청 마감 12월 20일 QR코드 띄워 주세요"):
# its value stays when a note follows it in the same piece.
_LABELLED = re.compile(r"[^\s:：]{1,8}(\s[^\s:：]{1,8})?\s*[:：]|(신청\s*)?(마감|기한|기간|일시|날짜|시간|장소|회비|비용|참가비|일정)(은|는)?\s"
                       r"|(신청|접수|등록|모집|참가)(은|는)\s")
# Not a detail but who the note is for, or that it is one, as the whole label: "미디어팀: 2부 예배 때 QR 띄워
# 주세요", "방송실:", "참고:", "※ 미디어팀:"; not a detail's label with such a word in it ("영상 제출:", "요청 사항:").
_MEMO_LABEL = re.compile(
    r"(미디어|방송|영상|자막|음향|PPT|피피티)\s*(팀|실|담당자?)(\s*(여러분|님|분들))?(께|에게|에)?(\s*(참고|요청|부탁|메모))?"
    r"|미디어|PPT|피피티|참고|요청|부탁|메모|비고",
    re.IGNORECASE,
)
# A detail whose value can be words alone ("장소: 본당", "문의: 청년부 간사", "회비: 무료"); any other needs a number.
_WORDY_FIELD = re.compile(r"장소|위치|문의|연락|대상|준비물|담당|강사|주제|일시|날짜|시간|일정|기간|마감|기한|회비|비용|참가비"
                          r"|인원|정원|복장|모임|예배|신청|접수|등록|모집|방법")
# A detail about when: a service time in its value is the value's ("일시: 2부 예배 후"), not the note's.
_TIME_FIELD = re.compile(r"일시|날짜|시간|일정|기간|모임|예배|때")
# What makes one name with the thing a note names: "홍보 이미지", "신청 링크", "참가 신청 QR".
_NAME_PART = re.compile(r"홍보|신청|신청서|안내|행사|모집|등록|접수|참가|참여|광고|설문|후원")
# How a note asks for it to be shown: "크게", "꼭", "같이", "선명하게". A detail's value has none of these.
_HOW = re.compile(r"크게|작게|꼭|좀|좀더|더|잘|같이|함께|다시|바로|반드시|미리|먼저|따로|계속|그대로|꽉|가득|최대한|되도록"
                  r"|가급적|무조건|일단|우선|살짝|조금|약간|한번|잠깐|잠시|제발|부디|꼭좀|.+하게")
# At most two words of how before 띄 at the start of a line: "띄워 주세요.", "꼭 띄워 주세요.", "바로 띄워 주세요!".
_LEAD_IN = re.compile(r"\s*((?:\S+\s+){0,2}?)띄")
# What 띄우다 floats or sends rather than shows: "소원 풍선을 하늘 높이 띄워", "얼굴에 미소를 띄워", "분위기를 띄워".
_FLOATED = re.compile(r"(소원)?(풍선|연|종이배|배|풍등|등불|소원등|드론|비행기|종이비행기|편지|엽서|미소|웃음|분위기|기분)"
                      r"(을|를|은|는|도|만|이|가|에|에다)?")
# A place on the screen; "앞", "옆", "위" and the like can also be where the event is ("본당 옆에").
_ON_SCREEN = re.compile(r"(오른쪽|왼쪽|우측|좌측|하단|상단|구석|모서리|우하단|좌하단|우상단|좌상단|한쪽|전체|가득|꽉)(쪽)?")
# A service or a week, which a time word can take: "2부 예배 때", "3주 동안".
_SESSION = re.compile(r"\d+\s*(부|주|차|회차|주차|번째)\S*")
_RANGE_MARK = re.compile(r"[-–—~～〜]+")
# A mark that sets a note off: "마감: 12월 20일 ※ 신청 링크 띄워 주세요".
_NOTE_MARK = re.compile(r"(?:[※→▶▷☞➡*★☆●○■□◆◇✔✓☑📌>]|=>|->)+")
# The right side of a range: "오후 2시 - 5시", "12월 1일 - 12월 20일", "10:00 - 12:00"; not "12월 20일 - 2부 예배 후".
_DATE_OR_TIME = re.compile(r"\d+\s*(월|일|시|분|:\d{2})|\d{1,4}\s*[./]\s*\d")
_LIST_MARK = re.compile(r"^\s*([-*•·▪◦→▶☞➡](?=\s|[가-힣A-Za-z0-9(\[<\"'])|\d+[.)](?=\s|[가-힣])(?!\s*\d))\s*")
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
    if not _DISPLAY_STEM.search(line) or (context and _finishes(context, line)):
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
        if not is_note[k] or is_note[k - 1]:
            continue
        before = _unseparated(pieces[k - 1])
        other = _INSTEAD.sub("", _bare(before))
        if _INSTEAD.search(_bare(before)) and _only_names_something(other):
            is_note[k - 1] = True  # "포스터 말고, QR코드만 띄워 주세요": what is not to be shown
            named = mention_kinds(other, reference=True)
            if not named & asked[k]:
                kinds.update(refused(named))
        elif _only_names_something(before) and not (
            # "준비물: 여권 사본, 증명사진 / QR 띄워 주세요": the last thing in a list the line is about
            k >= 2 and not is_note[k - 2] and pieces[k - 2].endswith(",") and not _only_names_something(pieces[k - 2])
        ):
            is_note[k - 1] = True
            named = mention_kinds(before, reference=True)
            kinds.update(refused(named) if asked[k] <= NEGATIVE_KINDS else named)
        elif _CLAUSE_END.search(_bare(before.split()[-1])) and _about_the_file(before):
            is_note[k - 1] = True  # "포스터 확인하시고 꼭 띄워 주세요": the note's own clause
    if not kinds:
        return Notes(line)
    for k, piece in enumerate(pieces):
        if is_note[k] or not operator_talk(piece, same_line=True):
            continue
        j = k
        while _only_thanks(piece) and j and not is_note[j - 1] and _dangles(pieces[j - 1]):
            j -= 1  # "기도해 주셔서 | 감사합니다": thanks that end a sentence begun before them
        if j == k or _TEAM_NAME.search(" ".join(pieces[j:k])):  # stays, unless it thanks the team
            is_note[j : k + 1] = [True] * (k + 1 - j)
    for k in range(len(pieces) - 1, 0, -1):  # "가능하면 QR 띄워 주세요", "미디어팀, QR 띄워 주세요": the note's opener
        opener = _bare(_unseparated(pieces[k - 1]))
        if is_note[k] and not is_note[k - 1] and _OPENER.fullmatch(opener) and not (
            ends_statement(opener) and not all(is_note[: k - 1])  # "일정이 변경되었습니다. 죄송합니다.": theirs
        ):
            is_note[k - 1] = True
    pieces, is_note = _keep_values(pieces, is_note, asked)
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
        cond = _IF_NOT_SHOWN.match(words, at) or (_IF_SHOWN.match(words, at) if negated else None)
        must = bool(cond) and not _WISH.match(words, cond.end())  # "QR 안 띄우면 신청을 못 해요": show it
        if not must and (negated or cond or _REFUSAL.match(words, at)):  # "QR은 안 띄워도 돼요"
            before = words[start : start + negated.start()] if negated else words[start:at]
            if not _shown_elsewhere(before):
                named = _object_kinds(before)
                if named is None:
                    named = next((k for k in (mention_kinds(n, reference=True) for n in (before, *neighbours) if n)
                                  if k), set())
                kinds |= refused(named)
            start = end
            continue
        before = words[start : start + negated.start()] if negated else words[start:at]
        if not (must or _is_request(words[at:])) or _shown_elsewhere(before):
            start = end
            continue
        named = _object_kinds(before)
        # "포스터 말고 QR코드만 띄워 주세요", "QR 없이 띄워 주세요": not the poster, not the QR code
        alts = _INSTEAD_OF.finditer(before) if _LEFT_OUT.search(before) else ()
        left_out = [o for o in (_word_kinds(_bare(alt.group(1))) for alt in alts) if o]
        gone = set().union(*left_out)
        if named is None:  # nothing named: what the sentence around it names, but for what is left out
            # "(QR 꼭 띄워 주세요. 띄워 주지 않으면 신청을 못 해요)": what the request before it in the same note showed
            earlier = mention_kinds(before) or kinds - NEGATIVE_KINDS - {"unclear"}
            named = next((k for k in (earlier - gone, *(mention_kinds(n) - gone for n in neighbours if n)) if k), set())
            if not named and _SCREEN_PLACE.search(before):
                named = {"image"} - gone  # not "포스터 없이 화면에 띄워 주세요"
            if not named and not gone:  # "띄워 주세요" on its own: a note, though what it asks for is not known
                named = {"unclear"}
        for other in left_out:
            if not other & named:
                kinds |= refused(other)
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
        if not named and k and _word_kinds(words[k - 1]) is None:
            named = _word_kinds(words[k - 1] + words[k])  # "카드 뉴스 첨부했으니", as _object_kinds reads it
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
    if same_line and (_only_thanks(core) or _SORRY_FOR_CARD.match(core)):
        return True
    names = bool(QR_WORD.search(core) or PICTURE_NOUN.search(core) or LINK_NOUN.search(core)
                 or ATTACHMENT_NOUN.search(core))
    attached = bool(_ATTACHED.search(core)) or (same_line and _just_sent(core))
    if names and attached and _TEAM_NAME.search(core):
        return True  # "QR코드는 미디어팀 단톡방에 올려 드렸어요": sent to the team, wherever
    if ELSEWHERE.search(core) or _ASKS_CONGREGATION.search(core):
        return False
    return (attached and (names or "첨부" in core)) or (
        names and bool(_LOCATION_TALK.search(core) or _REFERENCE_ONLY.search(core))
    )


def _just_sent(piece: str) -> bool:
    """Whether a piece says the file was just sent or put up, naming nothing but the file before it:
    "포스터 보내드려요", "홍보 이미지 보내드려요", "QR이랑 포스터 같이 올려 두었습니다"; not "단체 사진은
    청년부실에 올려 두었습니다", "신청서 양식 보내드려요" or "신청 링크는 따로 보내 드립니다"."""
    sent = _JUST_SENT.search(piece)
    if not sent:
        return False
    words = [w for w in _words(piece[: sent.start()]) if not _HERE_NOW.fullmatch(w)]
    # "홍보 이미지", "신청 QR": one name with the file; a link named so goes to the people who apply
    named = [w for w, nxt in zip(words, [*words[1:], ""])
             if not (_NAME_PART.fullmatch(w) and (PICTURE_NOUN.match(nxt) or QR_WORD.match(nxt)))]
    return _only_names_something(" ".join(named))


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
    seps = [m for m in _TITLE_SEP.finditer(rest) if not _joins(rest, m)]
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
    rest = _squeeze(rest).strip(" -–—/|:：*※→▶☞➡")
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
            if not nxt or not (_unclosed(joined) or (not ends_statement(joined) and _lead_in(nxt) is not None)):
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
    if bare in ("주기", "주시기") and _REASON.match(nxt):
        return False  # "띄워 주기 때문에", "띄워 주시기 위해"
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
        if _is_adnominal(word) or (_CLAUSE_END.search(word) and _sent(" ".join(words[: k + 1]))):
            return False  # "단톡방에 올린 …", "카톡으로 보내드렸으니 …": where it was sent, not where it is shown
        place = _PLACE.fullmatch(word)
        if not place:
            continue
        owner = re.sub(r"의$", "", words[k - 1]) if k else ""
        if ELSEWHERE.search(place.group(1)) or ELSEWHERE.search(word) or (owner and ELSEWHERE.search(owner) and not _PLACE.fullmatch(owner)
                                               and not _is_adnominal(owner)):
            return True
        if SCREEN_WORD.search(place.group(1)):
            return False
    return False


def _lead_in(line: str) -> str | None:
    """The words of how before 띄 at the start of a line ("" for "띄워 주세요.", "꼭 " for "꼭 띄워 주세요."), or None
    when the line starts some other way."""
    lead = _LEAD_IN.match(line)
    if not lead or not all(_HOW.fullmatch(w) or _SKIP.fullmatch(w) for w in map(_bare, lead.group(1).split())):
        return None
    return lead.group(1)


def _finishes(context: str, line: str) -> bool:
    """Whether a line starting at 띄 ends a sentence for the congregation begun on the line before: "매일 읽은 뒤
    인증 사진을 목장 단톡방에" / "띄워 주세요.", "소원 풍선을 하늘 높이" / "꼭 띄워 주세요!". Such a line is not a
    bare request to show what the line before names."""
    lead = _lead_in(line)
    if lead is None or len(_DISPLAY_STEM.findall(line)) > 1 or BRACKETED.search(line):
        return False
    first = find_notes(context).text.strip()
    if not first or ends_statement(first):
        return False  # a finished sentence: the line is a note of its own, about what that sentence names
    return not find_notes(f"{first} {line.strip()}").kinds and _for_the_congregation(f"{first} {lead}")


def _for_the_congregation(before: str) -> bool:
    """Whether the words before 띄워 send or float something other than the slides: "인증 사진을 목장 단톡방에",
    "인증 사진 찍어 단톡", "소원 풍선을 하늘 높이"; not "포스터는 수정 없이 그대로" or "성경 구절을 화면에", which
    a note to the team broken over two lines can say too."""
    if _shown_elsewhere(before):
        return True
    words = [w for w in map(_bare, before.split()) if w and not (_HOW.fullmatch(w) or _SKIP.fullmatch(w))]
    if not words or SCREEN_WORD.search(before):
        return False
    if ELSEWHERE.search(words[-1]) and not _PLACE.fullmatch(words[-1]):
        return True  # "사진 찍어 단톡 띄워 주세요", as _object_kinds reads it on one line
    for word in reversed(words):
        if ends_statement(word) or _word_kinds(word) is not None:
            return False
        if _FLOATED.fullmatch(word):
            return True
    return False


def _object_kinds(before: str) -> set[str] | None:
    """What the words before 띄워 name as the thing to show; set() when it is something else, None when
    they name nothing ("화면에 크게 띄워 주세요")."""
    words = _words(before)
    listed = [_word_kinds(_bare(p.strip())) if len(p.split()) == 1 else None for p in before.split(",")]
    if len(listed) > 1 and all(k is not None for k in listed):  # "(포스터, QR 띄워 주세요)": each of them
        return set().union(*listed)
    after_place = False
    for k in range(len(words) - 1, -1, -1):
        word = words[k]
        if _AS_TEXT.fullmatch(word) or (k and _AS_TEXT.fullmatch(f"{words[k - 1]} {word}")):
            return {"text"}
        if (glued := _INSTEAD_OF.fullmatch(word)) and _word_kinds(glued.group(1)) is not None:
            return _object_kinds(" ".join(words[:k]))  # "QR없이 띄워 주세요": what is left out is not shown
        if k and _INSTEAD.fullmatch(word) and _word_kinds(words[k - 1]) is not None:
            return _object_kinds(" ".join(words[: k - 1]))  # "QR 없이 띄워 주세요"
        named = _named_kinds(words, k)
        if named is not None:
            return named
        if k and _word_kinds(words[k - 1] + word) is not None and _word_kinds(words[k - 1]) is None:
            return _word_kinds(words[k - 1] + word)  # "카드 뉴스"
        if _DEICTIC.fullmatch(word):
            return None
        if k and _ATTACHED_THING.fullmatch(word) and _ATTACHED_BY.search(" ".join(words[:k])):
            return _object_kinds(" ".join(words[:k])) or {"image"}  # "첨부한 거", "QR 첨부한 거"
        if k < len(words) - 1 and ends_statement(word):
            return None  # an earlier sentence ("QR 첨부했어요 띄워 주세요"): see mention_kinds
        if _CLAUSE_END.search(word) and _about_the_file(" ".join(words[: k + 1])):
            return None  # "포스터 첨부했으니 띄워 주세요": what that clause names (see mention_kinds)
        # "수정 없이 그대로", "빠짐없이": how, like a place word (what is left out was read above)
        place = bool(_TIME_OR_PLACE.fullmatch(word) or _POSITION.fullmatch(word) or _DURING.fullmatch(word)
                     or word.endswith("없이"))
        if ELSEWHERE.search(word) and not place and not after_place:
            return set()  # "사진 찍어 단톡 띄워 주세요"; not "카톡 공지 후에 띄워 주세요", a time
        if place or _SKIP.fullmatch(word) or _ADDRESSEE.fullmatch(word) or _is_adnominal(word):
            after_place = after_place or place
            continue
        if after_place and not _PARTICLE_END.search(word):
            continue  # "화면 오른쪽에", "광고 시간에", "광고 시간 동안": a noun before a place word belongs to it
        return set()
    return None


def _about_the_file(clause: str) -> bool:
    """Whether a clause before 띄워 says what was done with the file sent to the team, or where it is:
    "포스터 첨부했으니", "QR코드는 맨 아래에 있으니", "포스터 확인하시고"; not "인증 사진을 찍으시고"."""
    names = any(_word_kinds(w) is not None for w in _words(clause))
    return bool(_sent(clause) and (names or "첨부" in clause)) or (
        names and bool(_LOCATION_TALK.search(clause) or _FILE_VERB.search(clause))
    )


def _sent(clause: str) -> bool:
    """Whether a clause leading into 띄워 on its line says the file was sent or put up: "첨부했으니",
    "보내드렸으니", "올려 두었으니"."""
    return bool(_ATTACHED.search(clause) or _JUST_SENT.search(clause))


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
        both = words[j].endswith("도") and words[j + 1].endswith("도")  # "포스터도 QR도"
        if not (_COORD_END.search(words[j]) or both) and (j + 1 >= len(words) or words[j + 1] not in _CONJUNCTION):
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
        if not (negated or _IF_NOT_SHOWN.match(text, m.start()) or _REFUSAL.match(text, m.start())
                or _is_request(text[m.start() :])) or _shown_elsewhere(text[:at]):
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


# A playful spelling of a final ending ends a statement as the plain one does: "띄워 주세용", "안 띄워도 돼용",
# "감사합니당". Only after a verb's syllable: not "내용", "비용", "참여".
_PLAYFUL_END = re.compile(r"(?:(?<=[세줘셔돼되해려어아워와게래네예에])용|(?<=[세줘해돼려])여|(?<=세)[염욤]|(?<=니)당)(?=[^가-힣]*$)")


def _pieces(text: str) -> list[str]:
    """A line cut where a note can end or start: after a sentence, after a word that ends a statement, a
    comma or a connective ending ("…신청해 주시고"), and before " / ", " | " and " - ".

    Not inside a dotted date ("2026. 12. 20.") or a range ("오후 2시 - 5시"), not after the request's own 면
    ("띄워 주시면 됩니다"), not after a connective that leads into 띄워 ("크게 해서 띄워 주세요"), and not after
    what a note leaves out ("포스터 말고요, 띄워 주세요")."""
    cuts = {m.start() for m in sentence_ends(text)}
    dates = [(d.start(), d.end()) for d in DOTTED_DATE.finditer(text)]
    for m in re.finditer(r"\S+(?=\s)", text):
        word = m.group()
        if word.endswith(".") and any(s < m.end() < e and text[m.end() :].lstrip()[:1].isdigit() for s, e in dates):
            continue  # "2026." and "12." in "2026. 12. 20."
        glued = _INSTEAD_OF.fullmatch(_bare(word))
        if _INSTEAD.fullmatch(_bare(word)) or (glued and _word_kinds(glued.group(1)) is not None):
            continue  # "포스터 말고요 띄워 주세요", "QR없이요, 띄워 주세요": what is left out leads into the note
        plain = _PLAYFUL_END.sub(lambda e: "다" if e.group() == "당" else "요", word)
        if ends_statement(plain) or word.endswith((",", ".", "!", "?", "。")):
            cuts.add(m.end())
        elif _CONNECTIVE.search(_bare(word)) and not (
            (_bare(word).endswith("면") and _SHOW_IF_END.search(text[: m.end()]))  # not "띄워 주시고 …"
            or text[m.end() :].lstrip().startswith("띄")
        ):
            cuts.add(m.end())
    for m in re.finditer(r"\s(?:[/|→]|[-–—])\s", text):
        left, right = re.search(r"\d\S*$", text[: m.start()]), re.match(r"\d\S*", text[m.end() :])
        if m.group().strip() in "-–—" and left and right:
            units = [re.sub(r".*\d", "", side.group()) for side in (left, right)]  # "부" and "부" in "1부 - 2부"
            if _DATE_OR_TIME.match(right.group()) or units[0] in ("", units[1]):
                continue  # a range: "오후 2시 - 5시", "12월 1일 - 12월 20일", "1부 - 2부"
        cuts.add(m.start())
    out, start = [], 0
    for cut in sorted(cuts) + [len(text)]:
        piece = text[start:cut]
        if piece.strip():
            out.append(piece.strip())
        start = cut
    return out


def _keep_values(pieces: list[str], is_note: list[bool], asked: list[set[str]]) -> tuple[list[str], list[bool]]:
    """The pieces, with the value of a detail line kept in front of a note in the same piece:
    "- 일시: 12월 24일(목) 저녁 7시 포스터 띄워 주세요" keeps "일시: 12월 24일(목) 저녁 7시"."""
    out: list[str] = []
    gone: list[bool] = []
    for k, (piece, note, found) in enumerate(zip(pieces, is_note, asked)):
        bare = _unseparated(piece)
        label = _LABELLED.match(bare) if note and found else None
        at = _value_end(bare, label) if label else None
        j = k
        while note and found and not label and j and not is_note[j - 1] and pieces[j - 1].endswith(","):
            j -= 1  # "준비물: 성경, | 필기도구 QR 띄워 주세요": the list's last item is in the note's piece
            if label := _LABELLED.match(head := " ".join(_unseparated(p) for p in pieces[j:k])):
                end = _value_end(f"{head} {bare}", label)
                at = end - len(head) - 1 if end and end > len(head) + 1 else None
        if at:
            cut = len(piece) - len(bare) + at
            out += [piece[:cut].rstrip(), piece[cut:]]
            gone += [False, True]
        else:
            out.append(piece)
            gone.append(note)
    return out, gone


def _value_end(line: str, label: re.Match[str]) -> int | None:
    """Where the value of a detail line ends and the note after it starts: "마감: 12월 20일 | 화면 오른쪽 아래에 QR
    띄워 주세요", "마감: 12월 20일 | 홍보 이미지 띄워 주세요", "장소: 수양관 2층 세미나실 | QR 띄워 주세요".

    The note takes the words that make one name with what it names ("홍보 이미지"), and before them its own
    where, when and how ("화면 오른쪽 아래에", "광고 시간에", "2부 예배 때", "크게"); every other word is the
    value's ("세미나실", "청년 누구나", "현장 납부"). None when there is no value to keep ("미디어팀: 2부 예배 때
    QR 띄워 주세요", "1부: QR 띄워 주세요")."""
    at = _note_start(line)
    if at is None or _MEMO_LABEL.fullmatch(re.sub(r"^[\s※→▶☞➡*•·-]+|[\s:：]+$", "", label.group())):
        return None
    spans = list(re.finditer(r"\S+", line[label.end() : at]))
    raw = [m.group() for m in spans]
    i = len(raw) - 1
    if _word_kinds(_bare(line[at:].split()[0])) is not None:  # the note starts at what it names
        while i >= 0 and _NAME_PART.fullmatch(_bare(raw[i])):
            i -= 1
    timed = bool(_TIME_FIELD.search(label.group()))
    while i >= 0 and (j := _note_phrase(raw, i, timed)) is not None:
        i = j - 1
    while i >= 0 and _NOTE_MARK.fullmatch(raw[i]):
        i -= 1  # the mark goes with the note it sets off
    cut = label.end() + spans[i + 1].start() if i + 1 < len(spans) else at
    value = line[label.end() : cut]
    colon = label.group().rstrip().endswith((":", "："))
    return cut if re.search(r"\d", value) or (colon and value.strip() and _WORDY_FIELD.search(label.group())) else None


def _note_phrase(raw: list[str], i: int, timed: bool) -> int | None:
    """Where the note's own phrase that ends at raw[i] starts: how ("크게", "꼭"), where on the screen ("화면
    오른쪽 아래에") or when ("광고 시간에", "2부 예배 때", "3주 동안"). None when raw[i] is the value's: a number,
    a mark, a plain word ("세미나실"), where the event is ("본당 옆에"), or under a time label a time that does
    not say the announcements ("일시: 2부 예배 후")."""
    words = [_bare(w) for w in raw]
    word = words[i]
    if not re.search(r"[A-Za-z가-힣]", word) or re.search(r"\d", word):
        return None
    if _HOW.fullmatch(word) or _TEAM_NAME.search(word):
        return i
    spot = _PLACE.fullmatch(word)
    if SCREEN_WORD.search(word) or (spot and _POSITION.fullmatch(spot.group(1))):  # and the places before it
        j = i
        while j and (SCREEN_WORD.search(words[j - 1]) or _POSITION.fullmatch(words[j - 1])):
            j -= 1
        alone = j == i and not SCREEN_WORD.search(word) and not _ON_SCREEN.fullmatch(spot.group(1) if spot else word)
        return None if alone and j and re.fullmatch(r"[가-힣A-Za-z]+", words[j - 1]) else j  # "본당 옆에": the value's
    takes = _time_takes(word)
    if not takes:
        return None
    j = i
    while j and takes:  # what the time word takes: "광고 시간에", "2부 예배 때", "3주 동안"; not "1부 - 2부 예배 전에"
        prev = words[j - 1]
        if j >= 2 and _RANGE_MARK.fullmatch(raw[j - 2]) or not (
            _SESSION.fullmatch(prev) or takes == "noun" and re.fullmatch(r"[가-힣A-Za-z]+", prev)
        ):
            break
        j -= 1
        takes = "noun" if prev in ("시간", "순서") else "" if _SESSION.fullmatch(prev) else "service"
    if j == i and i and re.search(r"\d", raw[i - 1]) or timed and not any("광고" in w for w in words[j : i + 1]):
        return None  # "20일 전에", "2시 이후"; "일시: 2부 예배 후": when the event is
    return j


def _time_takes(word: str) -> str:
    """What a time word takes from the words before it: a noun ("예배 전에", "광고 시간에", "광고 시간 동안",
    "3주 동안", "예배 끝나고"), or only a service when its noun is in it ("2부 예배때"); "" for no time word."""
    place = _TIME_OR_PLACE.fullmatch(word)
    stem = word[: place.start(1)] if place else word
    if _DURING.fullmatch(word) or _DURING.fullmatch(stem) or stem in ("시간", "순서"):
        return "noun"
    return "service" if place and (place.group(1) in ("때", "때에", "때도", "동안") or stem.endswith(("시간", "순서"))) else ""


def tidy(prefix: str, pieces: list[str]) -> str:
    """What is left of a line once its notes are out, without stray separators, empty brackets or a space
    before punctuation; "" when no word is left ("📌", "※", "-")."""
    text = " ".join(p.strip() for p in pieces if p.strip())
    text = re.sub(r"^(?:[/|·:,→–—]\s*|-\s+)", "", text)
    text = re.sub(r"\s*(?:[,/|·:→]|[–—]|\s-)$", "", text)
    text = re.sub(r"[(（\[［【〈《<]\s*[)）\]］】〉》>]", "", text)
    text = re.sub(r"\s+([.,!?…)）\]］】〉》]|>(?![_.<^]))", r"\1", text)  # not " >_<"
    text = re.sub(r"([(（\[［【〈《<])\s+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if not re.search(r"[0-9A-Za-z가-힣]", text):
        return ""
    return prefix + text


def _joins(title: str, mark: re.Match[str]) -> bool:
    """Whether a mark in a title is part of it, not a separator before a note: one between two letters or digits
    ("1:1", "2026-2027", "D-30", "3/4분기", "청년부/대학부 연합 수련회") or between two things to show
    ("포스터/QR"); not one before the thing a note shows or before the note's own words ("여름 VBS/QR 띄워 주세요",
    "성탄 발표회/텍스트로 띄워 주세요", "성탄 발표회-홍보 포스터 띄워주세요"), nor one with spaces around it."""
    if mark.group() != mark.group().strip() or mark.start() == 0 or mark.end() == len(title):
        return False
    before = _TITLE_SEP.split(title[max(0, mark.start() - 40) : mark.start()])[-1].split()  # the word before it
    nxt = _TITLE_SEP.search(title, mark.end())
    after = title[mark.end() : nxt.start() if nxt else len(title)].split()  # the words up to the next mark
    if not before or not after:
        return False  # "수련회 / /QR 띄워 주세요": a mark next to another
    if _word_kinds(after[0]) is not None:
        return _word_kinds(before[-1]) is not None
    left, right = title[mark.start() - 1], title[mark.end()]
    if not (left.isalnum() and right.isalnum()):
        return False
    return (left.isascii() and right.isascii()) or not _starts_a_note(" ".join(after))


def _starts_a_note(words: str) -> bool:
    """Whether the words after an unspaced mark in a title, up to the next mark, start a note: "텍스트로 띄워
    주세요", "홍보 포스터 띄워주세요", "2부 예배 때 QR 띄워 주세요"; not "대학부 연합 수련회 QR 띄워 주세요" or
    "2부 성가대 모집 포스터 띄워주세요", where the title goes on before its note."""
    at = _note_start(words)
    if at is None:
        return False
    lead = [w for w in map(_bare, words[:at].split()) if w]
    while lead and _NAME_PART.fullmatch(lead[-1]):
        lead.pop()  # "홍보 포스터": one name with what the note shows
    after_place = False
    for word in reversed(lead):
        place = bool(_TIME_OR_PLACE.fullmatch(word) or _POSITION.fullmatch(word) or _DURING.fullmatch(word))
        how = _AS_TEXT.fullmatch(word) or SCREEN_WORD.search(word) or _HOW.fullmatch(word) or _SKIP.fullmatch(word)
        if place or how:
            after_place = after_place or place
        elif not (after_place and not _PARTICLE_END.search(word)):  # "2부 예배 때": the nouns a time word takes
            return False
    return True


def _only_names_something(piece: str) -> bool:
    """Whether a piece only names things to show: "포스터,", "첨부한 포스터와", "포스터 /"."""
    words = _words(_unseparated(piece))
    return bool(words) and all(
        w in _CONJUNCTION or _ATTACHED_MOD.fullmatch(w) or _word_kinds(_COORD_END.sub("", w) or w) is not None
        for w in words
    ) and any(_word_kinds(_COORD_END.sub("", w) or w) is not None for w in words)


def _only_thanks(piece: str) -> bool:
    """Whether a piece only thanks or asks: "감사합니다!", "미리 감사드려요^^", "부탁드립니다"."""
    return bool(_THANKS_ONLY.fullmatch(_unseparated(piece).strip(_PUNCT + " ").rstrip(_PUNCT + "^ㅎㅋ♡♥ ")))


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
