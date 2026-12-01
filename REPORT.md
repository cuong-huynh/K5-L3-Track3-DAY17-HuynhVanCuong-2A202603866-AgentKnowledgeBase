# Báo cáo Lab Day 17 — Agent Knowledge Base

> Sao chép tệp này thành `REPORT.md` ở gốc repo. Tối đa 4 trang. Mỗi nhận định nên dẫn về một con số hoặc một câu hỏi cụ thể (`q11`, `q14`…).

**Họ tên:** Huỳnh Văn Cường · **MSSV:** 2A202603866 · **Provider / model:** `LLM_PROVIDER=anthropic`, `MODEL_STRONG=claude-sonnet-5-5`, `MODEL_FAST=claude-haiku-5-5`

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

| Câu hỏi | Gold page | `fixed` top-6 có gold? | `heading` top-6 có gold? |
|---|---|---|---|
| … | … | … | … |

Vì sao breadcrumb và tokenizer tách `camelCase` giúp BM25?

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| (dừng ngay bước 1) | | | |
| (phải `follow_links`) | | | |
| q24 hoặc q25 | | | |

Agentic tốn thêm bao nhiêu lời gọi LLM / token so với flat?

## 4. Compiled wiki

- Dòng `CONFLICT:` tìm được (trích nguyên văn) và kết quả kiểm tra trên trang gốc: …
- Chi phí index wiki (`out/index_costs.json`): … lời gọi, … token vào / … token ra.

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| … | … | … |

- Tỉ lệ triple bị loại: sai ontology …%, sai evidence …%.
- 3 triple hữu ích nhất: …
- 1 triple sai lọt qua bộ lọc, và vì sao lọt: …

## 6. GraphRAG

- q11: trang nào lọt vào subgraph? So với top-6 của flat: …
- Bỏ hub cut-off thì sao (số node, chất lượng câu trả lời): …

## 7. Benchmark

Dán bảng chính từ `out/benchmark.md`:

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|

1. Hệ thống thắng ở từng loại câu, và vì sao (1–2 câu cụ thể làm dẫn chứng): …
2. Recall có giải thích được accuracy không? Trường hợp recall cao mà vẫn sai: …
3. Điểm hoà vốn của wiki / graph (cách tính và kết quả): …
4. Kiểm tra tay 5 câu: đồng ý với judge …/5. Thiên lệch có thể có khi judge cùng model với generator: …

Giới hạn của kết quả (cỡ mẫu, số lần chạy, giá token có thật hay placeholder): …

## 8. Khuyến nghị

> *"Với một bộ tài liệu SDK thật của công ty, tôi sẽ chọn … vì …"*

(3–5 câu, dựa trên số liệu ở mục 7.)
