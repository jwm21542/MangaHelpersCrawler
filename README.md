# MangaHelpersCrawler

### Walks MangaHelpers' manhwa forum - thread list, then every post - capturing author, exact ISO timestamp, body and reaction count.

Live-tested on **2026-11-27 (UTC)** from a Korean IP with plain `requests`, no login and no API key. The collected sample in `samples/mangahelpers_sample.csv` holds **25 real rows** from that run.

The complete research record for **all 16 platforms** that were probed (including the ones that are blocked and why) is in [`docs/ALL_PLATFORMS_TESTED.md`](docs/ALL_PLATFORMS_TESTED.md).

### What it collects

The manhwa subforum is a long-running English forum where Korean titles (The Breaker, The God of High School, DICE …) are discussed chapter by chapter, with post-level timestamps that go back to 2009.

### How it gets the data

**Server-rendered XenForo HTML.** No login for reading.

```
GET https://mangahelpers.com/forum/forums/manhwa.966/            (26 threads listed)
GET https://mangahelpers.com/forum/threads/<slug>.<id>/page-N    (20 posts per page)
```

* Thread list: `.structItem--thread` with `a[href*='/threads/']` (title) and the latest-post `time[datetime]`.
* Posts: `article.message` → `.message-name` (author), `time[datetime]` (exact ISO timestamp), `.bbWrapper` (body), `.reactionsBar` (reaction names).
* Next page exists when `a.pageNav-jump--next` is present; page URLs are the thread URL + `page-N/`.

### Required Libraries

```
python -m pip install -r requirements.txt
```

`requests`, `beautifulsoup4`, `lxml` — nothing else. No browser, no account, no token.

### Usage

```
python MangaHelpersCrawler.py                                   # defaults, 25-ish rows
python MangaHelpersCrawler.py --limit 50 --out my_run.csv
```

| Flag | Default | Meaning |
|------|---------|---------|
| `--forum` | `…/forums/manhwa.966/` | forum URL |
| `--threads` | `2` | threads to open |
| `--pages` | `1` | post pages per thread |
| `--limit` | `25` | max rows |
| `--out` | `MangaHelpersCrawlerResults.csv` | output CSV path |
| `--days N` | off | only items from the last N days (`7` = last week, `30` = last month) |
| `--since YYYY-MM-DD` | off | only items on/after that day (midnight UTC); a full `YYYY-MM-DD HH:MM` works too |
| `--until YYYY-MM-DD` | off | only items on/before that day (through 23:59:59 UTC) |
| `--drop-undated` | off | also drop rows whose date the site did not print (they are kept by default) |

Examples:

```
python MangaHelpersCrawler.py --limit 5 --out quick.csv
```

The CSV is written UTF-8 with a BOM so Excel opens Korean/Chinese text correctly.

### Date filtering

Every row carries `post_created_time` (UTC), so a run can be limited to a window:

```
python MangaHelpersCrawler.py --days 7 --pages 5      # posts from the last week
python MangaHelpersCrawler.py --days 30 --pages 10   # the last month
python MangaHelpersCrawler.py --since 2026-11-01 --until 2026-11-15
```

`--days` and `--since` cannot be combined (pick one); `--until` works with either. `--limit` counts the rows that survive the filter, so `--days 7 --limit 60` is 60 recent rows, not 60 rows minus the old ones.

**Early stop.** There is none here on purpose: a XenForo thread pages oldest-first, so the newest posts of a long thread sit on its last pages — stopping early would miss exactly the recent posts the filter is for. Give enough `--pages` to reach the last page of each thread.

**Undated rows.** A row whose date the site never printed is kept, because a missing date is not evidence of an old item; the CLI reports how many such rows it kept, and `--drop-undated` drops them instead.

### Output schema

`post_detail, platform, post_like, post_created_time, post_source, genre, author, title, topic, language, post_id`

| HTML element | Column |
|--------------|--------|
| `.bbWrapper` | `post_detail` |
| `.message-name` | `author` |
| `time[datetime]` | `post_created_time` (exact, UTC) |
| reaction names in `.reactionsBar` | `post_like` (count) |
| `article[data-content]` | `post_id` |
| thread title | `title` |

`post_created_time` is **UTC** in `YYYY-MM-DD HH:MM:SS`.

### Notes and limits

* `post_like` is a **count of named reactions** (`Reactions: alice and bob` → 2), because XenForo does not publish a single like total here.
* Quotes and spoiler blocks are kept inline in `post_detail` (the `.bbWrapper` text), which is faithful but makes some rows long.
* The forum's 20-posts-per-page layout means `--pages 2` already gives 40 rows per thread.

Point `--forum` at another board (e.g. a specific title's forum) and the same crawler works; only the manhwa board was tested.

### Tests

```
python -m tests.test_parsers
```

crawl() is exercised offline against `tests/fixtures/mangahelpers_forum.html` + `mangahelpers_thread.html`. No network is needed for the tests.

### Etiquette

The crawler waits 0.8 s between calls to the same host (1.5 s on rate-limited APIs) and backs off on `429/5xx`. Keep that pacing: the sites rate-limit by IP, and a fast loop gets the whole block page instead of data.

---

# 망가헬퍼스 크롤러 — 망가헬퍼스 만화(manhwa) 포럼 스레드 크롤러

### 망가헬퍼스의 manhwa 포럼을 스레드 목록 → 게시글 순으로 훑으며 작성자·정확한 ISO 시각·본문·반응 수를 수집합니다.

**2026-11-27(UTC)** 한국 IP에서 일반 `requests`로, 로그인·API 키 없이 실제 테스트했습니다. `samples/mangahelpers_sample.csv`에는 그 실행에서 나온 **실제 25행**의 결과가 들어 있습니다.

### 무엇을 수집하나

manhwa 서브포럼은 《브레이커》·《갓 오브 하이스쿨》·《DICE》 같은 한국 작품을 회차 단위로 논의하는 영어권 포럼이고, 게시글 시각이 2009년까지 거슬러 올라갑니다.

### 동작 방식

**서버 렌더링 XenForo HTML**입니다. 읽기는 로그인이 필요 없습니다.

```
GET https://mangahelpers.com/forum/forums/manhwa.966/            (스레드 26개)
GET https://mangahelpers.com/forum/threads/<slug>.<id>/page-N    (페이지당 20개)
```

* 스레드 목록: `.structItem--thread`, `a[href*='/threads/']`
* 게시글: `article.message` → `.message-name`(작성자), `time[datetime]`(정확한 ISO 시각),
  `.bbWrapper`(본문), `.reactionsBar`(반응 이름)
* 다음 페이지는 `a.pageNav-jump--next` 존재 여부로 판단합니다.

### 설치

```
python -m pip install -r requirements.txt
```

`requests`, `beautifulsoup4`, `lxml` 세 개면 됩니다. 브라우저도, 계정도, 토큰도 필요 없습니다.

### 사용법

```
python MangaHelpersCrawler.py                          # 기본값 실행
python MangaHelpersCrawler.py --limit 50 --out my_run.csv
```

| 옵션 | 기본값 | 설명 |
|------|--------|------|
| `--forum` | `…/forums/manhwa.966/` | 포럼 URL |
| `--threads` | `2` | 열어 볼 스레드 수 |
| `--pages` | `1` | 스레드당 게시글 페이지 수 |
| `--limit` | `25` | 최대 행 수 |
| `--out` | `MangaHelpersCrawlerResults.csv` | 출력 CSV 경로 |
| `--days N` | 꺼짐 | 최근 N일만 (`7` = 지난 한 주, `30` = 지난 한 달) |
| `--since YYYY-MM-DD` | 꺼짐 | 이 날짜 이후(자정 UTC 기준)만; `YYYY-MM-DD HH:MM` 형식도 가능 |
| `--until YYYY-MM-DD` | 꺼짐 | 이 날짜 이전(23:59:59 UTC까지)만 |
| `--drop-undated` | 꺼짐 | 사이트가 날짜를 표시하지 않은 행도 버림(기본은 유지) |

CSV는 UTF-8(BOM)으로 저장되어 엑셀에서 한글·중국어가 깨지지 않습니다.

### 날짜 필터

모든 행에 `post_created_time`(UTC)이 있으므로 실행 범위를 기간으로 좁힐 수 있습니다.

```
python MangaHelpersCrawler.py --days 7 --pages 5      # posts from the last week
python MangaHelpersCrawler.py --days 30 --pages 10   # the last month
python MangaHelpersCrawler.py --since 2026-11-01 --until 2026-11-15
```

`--days`와 `--since`는 함께 쓸 수 없고(하나만), `--until`은 둘 중 어느 것과도 함께 쓸 수 있습니다. `--limit`은 필터를 통과한 행을 기준으로 셉니다. 즉 `--days 7 --limit 60`은 "최근 7일 안의 60행"입니다.

**조기 종료.** 여기서는 의도적으로 조기 종료가 없습니다. XenForo 스레드는 오래된 글부터 페이지가 나뉘므로, 긴 스레드의 최신 글은 마지막 페이지들에 있습니다. 일찍 멈추면 필터가 찾는 최근 글을 놓칩니다. 스레드 마지막 페이지까지 닿을 만큼 `--pages`를 주세요.

**날짜 없는 행.** 사이트가 날짜를 표시하지 않은 행은 기본적으로 유지합니다. 날짜가 없다는 것은 오래된 항목이라는 증거가 아니기 때문입니다. CLI가 그런 행이 몇 개인지 알려 주고, `--drop-undated`를 주면 함께 버립니다.

### 출력 컬럼

`post_detail, platform, post_like, post_created_time, post_source, genre, author, title, topic, language, post_id`

`post_created_time`은 **UTC** 기준 `YYYY-MM-DD HH:MM:SS` 형식입니다.

### 주의사항

* `post_like`는 **반응한 사람 수**(`Reactions: alice and bob` → 2)입니다. XenForo가 단일 좋아요 합계를 주지 않습니다.
* 인용·스포일러 블록도 본문에 그대로 포함되어 일부 행이 길어집니다.
* 페이지당 20개라서 `--pages 2`면 스레드당 40행을 얻습니다.

### 테스트

```
python -m tests.test_parsers
```

네트워크 없이 수집해 둔 fixture로 파서를 검증합니다.

### 수집 예절

같은 호스트에 0.8초 간격(속도 제한이 있는 API는 1.5초)을 두고, `429/5xx`에서는 백오프합니다.
사이트는 IP 기준으로 요청을 제한하므로 이 속도를 유지해 주세요. 빠르게 반복하면 데이터 대신 차단
페이지가 돌아옵니다.
