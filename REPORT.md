# Báo cáo Lab Day 17 — Agent Knowledge Base

> Sao chép tệp này thành `REPORT.md` ở gốc repo. Tối đa 4 trang. Mỗi nhận định nên dẫn về một con số hoặc một câu hỏi cụ thể (`q11`, `q14`…).

**Họ tên:** Huỳnh Văn Cường · **MSSV:** 2A202603866 · **Provider / model:** `LLM_PROVIDER=openai` (FPT `token-api.fpt.ai`), `MODEL_STRONG=DeepSeek-V4.1-Flash`, `MODEL_FAST=DeepSeek-V4.1-Flash`

## 0. Đọc repo (mục 0.1)

1. Vì sao benchmark công bằng giữa các hệ thống? Token của các thread song song được cộng vào đâu?
   Tất cả hệ thống gọi cùng `kb.llm.chat()` (cùng client, model, `max_tokens`); chỉ khác *ngữ cảnh* đưa vào. Cache theo content-hash và latency cache-hit vẫn ghi theo lần tạo gốc nên so sánh latency không bị lệch khi chạy lại. Token của worker trong `imap()` được `_merge` vào `Usage` của thread gọi (parent), không mất khi song song.
2. Metadata của một trang trong `data/raw/`; `prev/next`, `links`, `symbols` dùng ở phần nào?
   Front-matter: `url`, `title`, `section`, `prev`, `next`, `links`, `symbols` (+ body markdown). `prev`/`next` và `links` → cạnh `NEXT` / `LINKS_TO` ở graph deterministic (Part 5) và tool `follow_links` ở agentic (Part 3). `symbols` → node Symbol + cạnh `MENTIONS` / `MEMBER_OF` (Part 5) và gợi ý seed GraphRAG (Part 6).
3. Các loại câu hỏi trong `questions.json`; loại nào bạn đoán flat RAG sẽ thua (ghi lại để đối chiếu ở mục 7)?
   25 câu: `single_hop` (13), `multi_hop` (4), `cross_component` (3), `aggregation` (2), `conflict` (1), `unanswerable` (2). Dự đoán flat yếu hơn ở `multi_hop` / `cross_component` (cần nhiều trang), `conflict` q11 (hai phía mâu thuẫn), và `unanswerable` nếu không biết từ chối.

## 1. Khám phá corpus

| Section | Số trang |
|---|---|
| timeline-js | 24 |
| timeline-react | 21 |
| examples | 13 |
| features | 12 |
| installing | 10 |
| basics | 8 |
| best-practices | 7 |
| integrations | 6 |
| about | 5 |
| graph-nexus | 3 |
| site | 1 |

Tổng 110 trang. Trang dài nhất / ngắn nhất: `graph-nexus-timeline-js-api` (41 246 ký tự) / `examples-teammessages` (105 ký tự) · Số cặp gần trùng (khác section, Jaccard shingle-5 ≥ 0.5): **16** — hầu hết cặp `timeline-js` ↔ `timeline-react` (ví dụ `handling-time` Jaccard 0.978) · Top symbol: `Chart.load` (12 trang), rồi `Chart.layout` (10), `Chart.foreground` (8).

Nhận xét: Gần nửa corpus là hai bản Timeline gần trùng (`timeline-js` 24 + `timeline-react` 21, 16 cặp Jaccard ≥ 0.5), nên BM25 theo chunk dễ kéo nhầm framework (q14). Thông tin còn rải nhiều section (`basics` + `features` cho map/3D, q09–q10) và mâu thuẫn giữa trang PDF export với Security/third-party (q11), nên một top-k chunk phẳng khó đủ ngữ cảnh cho `multi_hop` / `cross_component` / `conflict`.

## 2. Chunking, BM25, flat RAG

So retrieval-only (top-6 BM25, không gọi LLM). Trên 23 câu có gold: cả hai strategy đều có ≥1 gold trong top-6 ở mọi câu; đủ *toàn bộ* gold: `fixed` 19/23, `heading` 20/23.

| Câu hỏi | Gold page | `fixed` top-6 có gold? | `heading` top-6 có gold? |
|---|---|---|---|
| q01 WebGL support | `…-integrations-webgl` | có | có |
| q05 self links | `…-features-self-links` | có | có |
| q08 Leaflet / map mode | `…-basics-map-mode` | có | có |
| q10 3D + map mode | `…-3d-view`, `…-map-mode` | có (≥1) | có (≥1) |
| q11 PDF third-party (conflict) | pdf-export + security + third-party | có 2/3 (thiếu `…-pdf-export`) | có **3/3** |
| q15 3D focal distance | `…-features-3d-view` | có | có |

`heading` thắng rõ ở q11: breadcrumb kiểu `PDF Export > Dependencies` giúp BM25 kéo đúng trang pdf-export vào top-6, trong khi cửa sổ `fixed` lệch sang architecture/security. Tokenizer tách `camelCase` và `GraphNexus.webGLSupport` thành `web`/`gl`/`support`… nên query “WebGL support” khớp symbol API dù viết hoa/chấm khác câu hỏi.

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 WebGL (single-hop) | 1 | `answer` | judge đủ ngay sau search ban đầu |
| map/3D (cross-component) | 1 | `answer` | search đầu đã kéo `…-3d-view` (đủ để trả lời); không cần thêm bước |
| q24 license cost (unanswerable) | 4 | `search` → `search` → **`follow_links`** → `search` | hết `max_steps`, `sufficient=False`; generator abstain: *The documentation does not cover this.* |

Agentic vs flat (cùng model, usage thật):

| Câu | flat calls (in/out) | agentic calls (in/out) | Thêm |
|---|---|---|---|
| q01 | 1 (585/86) | 2 (993/367) | +1 judge |
| map/3D | 1 (1133/189) | 2 (1609/307) | +1 judge |
| q24 | 1 (951/37) | 5 (7442/657) | +4 judge; ~7.8× token in |

Single-hop/đủ ngữ cảnh sớm: agentic chỉ thêm ~1 lời gọi fast. Câu unanswerable phải lặp retrieval (kèm `follow_links`) nên đắt hơn rõ; đổi lại đúng abstain thay vì bịa giá license.

## 4. Compiled wiki

- Dòng `CONFLICT:` (trích từ `data/wiki/export.md` / `dependencies-security.md`):
  - `CONFLICT: PDF export has no dependencies because the PDF writer is built into Nexus [graph-nexus-features-pdf-export] vs PDF export uses PDFKit and can also use SVG-to-PDFKit [graph-nexus-integrations-third-party-libraries].`
  - (bản security) `… vs "using Nexus PDF chart export requires importing PDFKit and optionally SVG-to-PDFKit as third-party plugins" [graph-nexus-about-security] …`
- Kiểm trang gốc: `…-pdf-export` mục Dependencies = “None. The PDF writer is built into Nexus…”; `…-about-security` và `…-third-party-libraries` nêu PDFKit / SVG-to-PDFKit → mâu thuẫn thật (q11). `--ask` wiki cũng flag contradiction.
- Near-dup: 16 trang (timeline-react → timeline-js). Chi phí index wiki (`out/index_costs.json`): **148** lời gọi, **256 959** token vào / **162 052** token ra, ~$0.09 (ước giá FPT/DeepSeek trong `.env`).

## 5. Knowledge graph

Build full: **613** node / **2024** cạnh; lớp cạnh: deterministic 1401 · llm 186 · derived 437. Chi phí graph index: 100 lời gọi (tiếp sau smoke 10), 117 848 / 139 232 token, ~$0.07.

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| Symbol / Page / Feature | 266 / 110 / 72 | node |
| MENTIONS / MEMBER_OF / LINKS_TO | 434 / 415 / 347 | deterministic |
| MENTIONED_IN / RELATED | 259 / 178 | derived |
| PART_OF / REQUIRES / CONFIGURED_BY | 75 / 51 / 31 | llm |

- Tỉ lệ triple bị loại (mẫu `--limit 10`): sai ontology **0%**, sai evidence **~3%** (1/29); full run giữ **186** triple hợp lệ.
- 3 triple hữu ích: `map mode -REQUIRES-> Leaflet` [about-security]; `PDF chart export -REQUIRES-> PDFKit` [about-security]; `forced RTL mode -REPLACED_BY-> RTL auto support` [right-to-left-text].
- 1 triple sai lọt lưới: `map mode -INCOMPATIBLE_WITH-> no third-party dependencies in the core library` — evidence chỉ nói “no third-party dependencies in the core library” (không nói map mode xung đột); `evidence_ok` vẫn pass vì quote có trên trang, nhưng quan hệ bị gán sai.

## 6. GraphRAG

- q11 (“Does PDF export require any third-party library?”): seed `ent:pdf export` + BM25 pages (`…-third-party-libraries`, `…-about-security`, `…-basics-architecture`). Subgraph ~**87** node / **131** cạnh; trong đó **29** page node gồm đủ gold conflict (`…-features-pdf-export`, `…-about-security`, `…-integrations-third-party-libraries`). Top-6 textualize ưu tiên theo số fact cite nên đôi khi kéo nhầm Timeline/webpack/loading-data; flat top-6 giữ đúng 3 trang gold + chart-export/architecture. Hybrid (`--hybrid`) bổ sung chunk flat → answer nêu PDFKit/SVG-to-PDFKit và “no required runtime deps”.
- Bỏ hub cut-off (`HUB_DEGREE` ∞): subgraph phình **87→178** node, **131→318** cạnh; top pages gần như không đổi; câu trả lời vẫn “Yes, PDFKit…” từ security/webpack — không rõ hơn, chỉ nhiễu hơn. Hub cut-off hữu ích để chặn lan qua node độ cao.

## 7. Benchmark

Dán bảng chính từ `out/benchmark.md`:

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 10% | 0% | 9.48 | 1.0 | 70 / 481 | 0.0002 | 0 |
| flat | 94% | 93% | 4.81 | 1.0 | 1048 / 197 | 0.0001 | 0 |
| agentic | 92% | 92% | 8.66 | 2.3 | 2231 / 393 | 0.0003 | 0 |
| wiki | 78% | 75% | 4.16 | 1.0 | 3154 / 207 | 0.0002 | 0 |
| graph | 66% | 72% | 3.60 | 1.0 | 2277 / 162 | 0.0002 | 0 |
| hybrid | 78% | 92% | 4.58 | 1.0 | 2509 / 177 | 0.0002 | 0 |

1. Hệ thống thắng ở từng loại câu, và vì sao (1–2 câu cụ thể làm dẫn chứng): `flat` dẫn `single_hop`/`multi_hop` (100%); `agentic`/`hybrid` thắng `cross_component` (100%, vd. q14 Timeline JS vs React — agentic gom đủ hai guide); `wiki` thắng `conflict`/`aggregation` (q11 flag CONFLICT PDFKit vs “no deps”; q07 centrality direction đủ hơn flat 0.5). `graph` yếu multi_hop (50%, q17/q18 abstain hoặc thiếu fact).
2. Recall có giải thích được accuracy không? Trường hợp recall cao mà vẫn sai: có tương quan (flat 93%/94%) nhưng không đủ: `graph` q03 recall 1.0 mà score 0 (abstain “docs do not cover” dù organic layout có trong context); `flat` q11 recall 1.0 score 0.5 vì chọn một phía PDFKit không nêu mâu thuẫn.
3. Điểm hoà vốn của wiki / graph (cách tính và kết quả): `n = index_cost / (cost_flat/q − cost_sys/q)`. Index wiki **0.0903**, graph **0.0739** USD; cost/q flat **0.0001**, wiki/graph **0.0002** → tiết kiệm ≤ 0 so với flat → **không bao giờ hoà vốn** trên chi phí hỏi. (So với agentic 0.0003, wiki tiết 0.0001/q → ~903 câu mới bù index.)
4. Kiểm tra tay 5 câu: đồng ý với judge **4/5**. Đồng ý: flat/wiki q11, graph q03, flat q14 (0.5 hơi chặt nhưng hợp lý). Không đồng ý: agentic q18 (answer đã nêu “future major” + “six months notice” mà score 0, reason rỗng — parse/judge lỗi). Thiên lệch cùng-model: có thể tự ưu tiên câu dài/hedge giống generator; conflict dễ cho 0.5 khi không dùng đúng từ “contradiction”.
5. Bootstrap 95% hiệu accuracy flat−agentic trên 25 câu × 1000: **[−0.06, 0.12]** chứa 0 → chưa đủ bằng chứng flat hơn agentic; flat−wiki **[0.02, 0.32]** không chứa 0.

Giới hạn của kết quả (cỡ mẫu, số lần chạy, giá token có thật hay placeholder): n=25, 1 lần chạy; `PRICE_*` trong .env là số FPT đã ghi (0.036/0.5) nhưng vẫn ước lượng cost báo cáo; cache LLM làm latency/cost lệch lần chạy lại.

## 8. Khuyến nghị

> *"Với một bộ tài liệu SDK thật của công ty, tôi sẽ chọn flat RAG (heading + BM25) làm mặc định vì accuracy 94%, recall 93%, rẻ và nhanh nhất trên corpus này; bật agentic khi câu cần nhiều trang/cross-component (q14); giữ compiled wiki như lớp soạn thảo CONFLICT cho hỗ trợ viên, không dùng graph/hybrid làm primary vì accuracy thấp hơn flat dù đã trả chi phí index và không bao giờ hoà vốn so với flat trên đơn giá hiện tại."*
