# ABAD 자막2 deck builder

Builds the weekly **자막2** PowerPoint from the public *아바드 주일 자료* Notion page: the 경배와 찬양
prompter, the 광고 slides and the 기도찬양 prompter, in the style of the reference deck. It also writes a
report of everything a person should check. It runs as a small HTTP service in Docker. Once a week
something calls it, or it schedules itself.

AI reads the sheet music, and shortens a 광고 title only when the rules can't make it fit. Everything
else is deterministic code.

## What one run does

1. **Reads Notion**, read-only through the page's public link, with no Notion token. It reads:
   - the 큐시트;
   - the week's 경배와찬양 and 기도찬양 cards: lyrics from code blocks or `.txt` files, sheet-music images, and 전달사항;
   - the 광고 card: its text, QR codes and posters.
2. **Reads each song's sheet music with Claude**. This is one request per song, sent in parallel. It returns:
   - the key and tempo;
   - the form;
   - intro, interlude and outro lengths and who plays them;
   - repeats the lyrics don't spell out;
   - short notes for the operator.

   The answer is checked against the lyrics: every stanza appears once and in order, and any extra
   repeat is reported. Answers are cached on disk, so running the same week again costs nothing
   unless the sheet, lyrics or 전달사항 changed.
3. **Builds the deck** with python-pptx, matching the reference deck's slide order, fonts, sizes,
   colours and positions:
   - Lyric text is sized so no line is wider than 11.6 in.
   - 광고 text is wrapped at natural points, never inside a date, time, phone number or amount. A day
     stays on the line of its time when that takes no extra line (`31일(목) 오후 2시`, `[12월 31일] 오전
     11시`, `12월 20일 주일 점심 12시`). A tilde after a sentence end, a cheer or a drawn-out ending is its
     tone and stays with its words (`많이 와 주세요~^^`, `고마워~`, `화이팅~`, `주세요오~`). A range tilde
     starts a line rather than ending one (`오전 10시` / `~ 오후 4시`, `밤 10시 30분` / `~ 익일 새벽 1시`,
     `만 19세` / `~ 만 39세`), a time with no end keeps its tilde (`오전 10시~`), and no line holds only
     `~` or other marks.
   - A long 광고 item is split over several slides before its text is shrunk. A sentence too long
     for one slide is cut where a reader would pause (a sentence end, a comma, ~며, ~고, or after a place
     such as `…본관에서`), not mid-phrase: never inside a range such as `15일(금)~17일(주일)`, before a
     bracketed phrase, between a verb and its helper (`모집하고 있으니`, `돕고 싶은`), after a role or a
     group doing something (`교사로서 섬기실`, `새가족부에서 준비한`), or between a place and its own verb
     (`본당에서 드리며`). Each piece is measured at the width it will have, beside the QR code or not, and
     a short line just before or after a cut sentence shares a slide with it where that saves a slide.
   - Notes to the people running the slides are followed and taken off the slides. `첨부한 이미지
     띄워주세요` (or `포스터 화면에 띄워 주시기 바랍니다`, `웹자보 띄워주세요`, `포스터 첨부했으니 띄워 주세요`,
     …) shows the item as its poster; `QR코드 화면에 띄워 주세요` puts its QR code on its text slide;
     `텍스트로 띄워 주세요` keeps it as text. A note may say when, for how long or how (`포스터는 예배
     끝나고 띄워 주세요`, `QR은 이번 주까지만 띄워 주세요`), may be broken over two lines, and may be spelled
     playfully (`QR 띄워 주세용 ㅎㅎ`, smiley and all). `포스터, QR, 신청 링크 띄워 주세요` asks for each.
     Notes not to show something are followed too: `QR은 안 띄워도 돼요`, `QR 없이 띄워 주세요` and
     `QR은 이번 주는 안 띄우면 안 될까요?` leave the QR code out, `포스터는 띄우지 마세요` and `포스터는 안
     띄우면 깔끔할 것 같아요` keep the item as text, and `포스터 말고 QR코드만 띄워 주세요` shows the QR code
     but not the poster; `QR 띄우지 않으면 신청을 못 해요` and `QR 안 띄우면 되게 곤란해요` ask for it.
     Only the note is removed: in `1월 10일까지 신청해 주세요. (QR코드 띄워 주세요)` the sign-up stays, and
     a detail keeps its value (`- 장소: 수양관 2층 세미나실 QR 띄워 주세요` keeps `- 장소: 수양관 2층
     세미나실`, and `- 마감: 12월 20일(주일) 예배 전까지 QR 띄워 주세요` keeps the whole deadline). A line
     headed for the team (`미디어팀: …`, `참고: …`) goes whole, and so do words to the team on a note's
     line (`포스터 보내드려요`, `안녕하세요, QR 보내드려요`, `늦게 보내 드려 죄송합니다`); thanks, apologies
     and promises to the congregation stay (`신청하시면 링크 보내 드립니다`, `신청해 주신 분들,
     감사합니다!`).
     A note after the ● title works too, and a mark between the title's words stays (`청년부/대학부
     연합 수련회 QR 띄워 주세요` keeps `청년부/대학부 연합 수련회`). A request to show something elsewhere
     (`인증 사진을 단톡방에 띄워 주세요`, also when broken before `띄워 주세요`) is meant for the congregation
     and stays on the slide, and so does a promise (`뽑힌 사진은 화면에 띄워 줄게요`). The report lists
     every note it followed.
   - Each picture on the card is taken for a QR code or a poster by its caption, else by its pixels
     when they show a QR code's corner squares (also on a coloured frame or card, in a phone screenshot,
     or on a sign-up card whose code sits in a white box, under a header band or in a frame, even when
     the code is a quarter of the card's width; a small code printed on a poster, or one in a poster's
     white details panel, leaves it a poster when the panel lists the details or the poster has artwork
     round it) unless its file name calls it a poster (`포스터`, `웹자보`, `전단`, `배너`, `홍보물`), else
     by its file name, else by its colour and shape. It goes to the item its caption or file name
     names. A file-name word names a title word it begins, or one it sits inside if it has three
     letters or more (`수련회 QR.png` names `겨울수련회`); words like `캡처`, `다운로드`, `제목 없는 디자인`
     or a lone `오후` say nothing, and a number such as a year counts for little. An unnamed poster
     goes to an item whose note asks for a picture, also when the item's own text takes sign-ups; a
     QR code attached with it is then left over, and the report says so. An unnamed QR code goes to the
     item whose note asks for one, else the one whose text points at a QR code, else the one mentioning
     a link or sign-up; a line about paying by QR (`카카오페이 QR로 결제 가능`, `QR 찍고 결제`) does not
     count unless it signs up that way (`QR 찍고 결제하시면 참가 확정`). On an item over several slides,
     or written as a poster part and a text part, the code goes with the sentence that says where it is
     or signs up with it. An uncaptioned picture that only its pixels call a QR code (such as a sign-up
     card with a big code), and whose file name says neither QR nor link, can be shown as the poster of
     an item that asks for one and wants no QR code, when its file name names that item or no other
     item asks for, points at or names a QR code; the report then asks you to check. An unnamed square
     picture to spare is preferred as that poster, whatever order the pictures are in, and the code then
     goes on the item's text part if it has one. Otherwise it stays a QR code, and an item left without
     its poster names it in the report.
     When two items are equally likely, or a picture fits no item, it is left out and the report says
     so; when it had to guess, the report asks you to check.
   - A 광고 title too long for one line is shortened, first by rules and then, if needed, by Claude.
4. **Checks the deck**: line widths, line counts, notes and QR size. It also renders preview contact
   sheets with LibreOffice.
5. **Writes the report** (`report.md` and `report.json`). It covers:
   - each song with its key and form;
   - repeats added (from the sheet, or from an `x2` in the lyrics when the sheet wasn't read);
   - shortened 광고 titles, and the notes on the 광고 card that were followed;
   - missing lyrics, images or QR codes;
   - songs the 큐시트 lists that don't match the card's song headings;
   - the other `[자막2]` items in the 큐시트 (BGM, videos, and so on);
   - warnings, QA results, and AI usage and cost.

Without an API key, or with `ABAD_AI=0`, the deck is still built from the lyrics alone. An
Interlude slide goes wherever the lyrics have a double blank line or a `간주` label, a stanza marked
`x2` is shown twice, and the report lists each of those slides to check (Interlude slides under
warnings, extra passes under repeats added).

## Set up with Docker

```bash
git clone https://github.com/cwon-z/ABAD-automation.git && cd ABAD-automation
cp .env.example .env          # then fill in ABAD_HUB_URL, ABAD_API_TOKEN and ANTHROPIC_API_KEY
docker compose up -d --build
curl http://localhost:8000/healthz
```

- `ABAD_HUB_URL`: the link to the public 아바드 주일 자료 page.
- `ABAD_API_TOKEN`: any long random string. Make one with
  `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
- `ANTHROPIC_API_KEY`: a Claude API key from the Claude Console (platform.claude.com).

To trigger it from elsewhere, the server must be reachable over HTTPS. Use a reverse proxy (Caddy,
nginx) or a tunnel (Cloudflare Tunnel, Tailscale Funnel). Set `ABAD_PUBLIC_BASE_URL` to that address
so download links point to it.

The image is about 1 GB, mostly LibreOffice for the previews.
`docker build --build-arg WITH_PREVIEW=0 .` makes a smaller image without previews.

## Run it every week

### Remote trigger

`POST /runs` starts a build for the coming Sunday:

```bash
curl -X POST https://abad.example.org/runs \
  -H "Authorization: Bearer $ABAD_API_TOKEN" -H "Content-Type: application/json" -d '{}'
```

It answers `202` with a `run_id` straight away. A run takes about a minute without AI and a few
minutes with it. Poll `GET /runs/{run_id}` until `status` is `ok`, `warnings` or `failed`. The answer
then holds `report_url` and, when a deck was built, `deck_url`; a failed run has only the report,
and its `summary` says why. These links carry a per-run download key, so you can share them without
the API token.

`scripts/trigger.sh` does all of this and saves the deck and report to `ABAD_OUT` (default: the
current folder). It checks the run every `ABAD_POLL` seconds (default 15) and waits through a server
restart. It exits with 0 when the deck was built and saved, and with 1 when the run failed, the server
could not be reached or refused the request (e.g. a wrong token), a download failed, or the run did
not finish within `ABAD_TIMEOUT` seconds (default 1800). `ABAD_NO_AI=1` runs it without AI:

```bash
ABAD_URL=https://abad.example.org ABAD_API_TOKEN=… scripts/trigger.sh              # coming Sunday
ABAD_URL=https://abad.example.org ABAD_API_TOKEN=… scripts/trigger.sh 2026-12-13   # a given Sunday
```

Call it from any scheduler, at a time when the week's 큐시트 and cards are filled in; the examples
use Saturday evening. A run before then fails, and its summary says what is missing (for example,
a 큐시트 cleared for the next week has no `경배와 찬양` row). Run it again once Notion is ready.

- **cron** on an always-on machine: `examples/crontab.txt`.
- **GitHub Actions**, in a *private* repository: `examples/github-actions-weekly.yml`.
- Any automation tool that can send an HTTP POST: n8n, Zapier, iOS Shortcuts.

### Built-in schedule

You can skip the external scheduler. Set `ABAD_WEEKLY_AT=SAT 21:00` (in `ABAD_TZ`, default
Asia/Seoul) and the server starts the run itself every week. Remote triggers keep working. A run
is started only while the server is up: if it is down at that time, that week's run is skipped, and
you can start it by hand with `POST /runs`.

### Notification

Set `ABAD_NOTIFY_URL` to a Slack, Discord or n8n incoming webhook, or any address that takes a
JSON POST with a `text` field. After every run, from the server or from `python -m abad run`
(`--no-notify` skips it), it gets a summary with:

- the download links (when `ABAD_PUBLIC_BASE_URL` is set): the report, and the deck when one was built;
- missing items;
- repeats added;
- shortened titles;
- the other `[자막2]` items.

Its first line is the run's summary; for a failed run it says why the run failed.

## API

Every endpoint except `/healthz` needs `Authorization: Bearer <ABAD_API_TOKEN>`. File downloads also
accept `?key=<download key>` in place of the token. There are no `/docs`, `/redoc` or `/openapi.json`
pages; the table below is the whole API.

| Method and path | What it does |
|---|---|
| `POST /runs` | Start a run. Every body field is optional (see below). Answers `202`, or `409` while another run is going. |
| `GET /runs` | Recent runs, newest first (`?limit=20`). |
| `GET /runs/latest`, `GET /runs/{run_id}` | Status, summary, links, the full report and the run's file list. |
| `GET /runs/{run_id}/deck` | The `.pptx`. |
| `GET /runs/{run_id}/report.md` | The report. |
| `GET /runs/{run_id}/files/{name}` | Other run files: `preview-1.png`, `service.json`, `arrangements.json`, `run.log`, … |
| `GET /healthz` | Liveness check (no auth). |

`POST /runs` body fields:

| Field | Meaning |
|---|---|
| `date` | Service date, `YYYY-MM-DD`. Default: the coming Sunday. |
| `wait` | `true` to answer only when the run is done. Some proxies time out first, so polling is safer. |
| `ai` | `false` to skip the AI for this run: sheet-music reading and 광고 title shortening. |
| `render` | `false` to skip the previews. |
| `arrangements` | Hand-written arrangements by song title. These songs skip the AI step. |

## When a week needs fixing

- **Fix it in Notion and run again.** Songs whose sheet, lyrics and 전달사항 didn't change come from
  the cache, so they cost nothing.
- **Give a song's arrangement by hand.** Pass it in `arrangements` (format:
  `examples/arrangements.example.json`), or save the same JSON as `overrides/YYMMDD.json` in the
  data volume.
- **Rebuild without Notion**, from what a run saved:
  `python -m abad run --service-json /data/runs/<run>/service.json`.
- **Compare with an approved deck**: `python -m abad compare approved.pptx built.pptx`. This lists
  the slides whose text, font sizes, notes or pictures differ, and exits with 1 if any do. Pictures
  are paired by where they sit and compared by position and size (0.1 in tolerance) and by content
  (an average hash): the same picture saved again still matches, another poster or QR code does not,
  but a small edit inside a picture, such as one changed date, may not show.

## Settings

The full list is in `.env.example`.

| Variable | Default | |
|---|---|---|
| `ABAD_HUB_URL` | – | Required. Link to the public 아바드 주일 자료 page. |
| `ABAD_API_TOKEN` | – | Required for `serve`. Bearer token for the API. |
| `ANTHROPIC_API_KEY` | – | Claude API key, for the sheet music and long 광고 titles. |
| `ABAD_PUBLIC_BASE_URL` | – | Public address used in download links (run results and notifications). Without it, notifications carry no links. |
| `ABAD_NOTIFY_URL` | – | Webhook (an `https://` address) that receives a summary after each run, from the server or `python -m abad run` (`--no-notify` skips it). |
| `ABAD_WEEKLY_AT` | – | Built-in schedule, e.g. `SAT 21:00`. |
| `ABAD_TZ` | `Asia/Seoul` | IANA time zone for dates and the schedule (`Asia/Seoul`, not `KST`). An unknown name stops `serve`, `run` and `fetch` with an error. |
| `ABAD_PORT` | `8000` | Port the API listens on. The container's health check uses it too, and `docker-compose.yml` publishes the same port on the host. |
| `ABAD_AI` | `1` | `0` turns the AI off: songs are laid out from the lyrics only, and 광고 titles are shortened by the rules alone. |
| `ABAD_MODEL` | `claude-opus-5-5` | Model for the AI steps: the sheet music and long 광고 titles. |
| `ABAD_EFFORT` | `high` | `low` … `max`, for reading the sheet music. Lower is cheaper. |
| `ABAD_AI_FALLBACKS` | `default` | Server-side fallback if the model declines a request. `off` disables it. |
| `ABAD_RENDER` | `1` | LibreOffice previews. |
| `ABAD_FONTS_DIR` | – | Folder of extra font files for the previews, e.g. GimpoGothic and Paperlogy. |
| `ABAD_ASSETS_DIR` | – | Folder with replacement `theme.jpeg`, `closing.jpeg` or `ad_bg.png`. |
| `ABAD_THEME_NAME`, `ABAD_CLOSING_NAME` | this year's | Names shown on the theme and closing slides. |
| `ABAD_KEEP_RUNS` | `30` | Run folders to keep (`0` = all). |

## Cost

A typical week has four or five songs, so about four or five requests with one sheet image each. With
Opus at `high` effort this should come to roughly $0.50–1 a week. That figure is an estimate: each
report shows the actual tokens and estimated cost of its run. A re-run with unchanged songs is free.
`ABAD_MODEL=claude-sonnet-5-5` costs about half.

## Fonts

The deck names Pretendard, GimpoGothic and Paperlogy 8 ExtraBold. They must be installed on the PC
that presents it, as they are now.

The image bundles Pretendard (SIL OFL), which is used to measure lyric lines and to draw the previews.
GimpoGothic and Paperlogy are not redistributed here. 광고 line breaks are calculated from measured
estimates, so the deck is right without those fonts; only the preview images use a substitute font.
For exact previews, put the font files in a folder, mount it, and set `ABAD_FONTS_DIR`.

## Accuracy

The 2026-12-06 deck was rebuilt from the same Notion data with the arrangements fixed by hand, then
compared with the approved deck:

- All 121 slides are present.
- 120 slides have the same text. The one difference is a 광고 line break.
- 120 slides have font sizes within 0.5 pt. The one exception is a lyric slide, where the reference
  deck itself was inconsistent.

## Without Docker

Python 3.11 or newer.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ABAD_HUB_URL=… .venv/bin/python -m abad run --date 2026-12-06      # one deck, then exit
ABAD_HUB_URL=… ABAD_API_TOKEN=… .venv/bin/python -m abad serve     # the HTTP API
```

The same commands work in the container, for example
`docker compose run --rm abad run --date 2026-12-06`.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The tests use invented lyrics and announcements, generated images, a stand-in for Notion and a fake
Claude client. They need no network and no keys. `tests/test_golden.py` compares a rebuild with an
approved deck kept outside this repository; set `ABAD_GOLDEN_DIR` to run it.

Code layout:

| Path | |
|---|---|
| `abad/notion/` | Read-only Notion client and the reader for the hub, cards and attachments. |
| `abad/lyrics.py`, `abad/ads.py`, `abad/textfit.py` | Lyrics, 광고 layout, text measurement. |
| `abad/ai.py`, `abad/arrangement.py` | The sheet-music request, and how its answer is checked (or replaced without AI). |
| `abad/deck/` | Slide plan and `.pptx` writer. |
| `abad/qa.py`, `abad/report.py`, `abad/compare.py` | Checks, previews, report, deck comparison. |
| `abad/pipeline.py`, `abad/server.py`, `abad/notify.py`, `abad/__main__.py` | One run, the HTTP API and scheduler, run notifications, the command line. |

## Limits

- Notion is read the way a browser reads a public page, through the endpoints the Notion website
  itself uses. Notion's official API is not used, because it needs an integration token. Notion can
  change those endpoints without notice; if it does, runs fail with a Notion error in the report
  until `abad/notion/client.py` is updated.
- Cards are found by their titles (`YYMMDD 경배와찬양`, `YYMMDD 기도찬양`, `YYYY-MM-DD 주일광고`).
  A card titled differently is reported as missing.
- The sheet-music reading is checked against the lyrics, but not against the sheet itself. The
  report lists every repeat it added, so check those slides before the service.
- Notes on the 광고 card and the pictures' places are worked out by rules over the wording, captions,
  file names and pixels, not by AI. An unusually worded note can stay on a slide, a sentence for the
  congregation can be taken for a note, a poster laid out like a sign-up card (a white panel holding
  little but a centred code, on a plain background) can be taken for a QR code, and a picture can go
  to the wrong item. The report lists every note it followed and every placement it guessed, so look
  over those before the service.

## Data handling

- Nothing is ever written to Notion, and no Notion button is pressed.
- Run folders (deck, report, the Notion data and files they used) live in the `/data` volume.
- For each song, the sheet images, lyrics and 전달사항 are sent to the Claude API to be read. A 광고
  title that is still too long after the rule-based shortening is sent too. Nothing else is.
