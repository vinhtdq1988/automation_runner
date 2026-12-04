# Tác vụ — Đối chiếu luồng Spec Kit

**Đầu vào** — [Đặc tả](spec.md), [kế hoạch](plan.md), [nghiên cứu](research.md), [mô hình dữ liệu](data-model.md) và [hướng dẫn nghiệm thu](quickstart.md).

**Tệp đích** — Mỗi tác vụ chỉ thay đổi hoặc rà soát một tệp là `specs/001-doi-chieu-spec-kit/report.md`. Các tệp và bản ghi dẫn nguồn được đọc để đối chiếu.

**Căn cứ chung** — Dùng bốn bản ghi trong mục [Cases from the Logs](../../.specify/assessments/phan-tich-idea-trong-idea-txt/research.md#cases-from-the-logs). Đọc JSONL đã được phép truy cập. Khi thiếu nguồn trực tiếp, dẫn vị trí phần trích đã lưu và nêu bản ghi cần bổ sung. Khi đánh giá cơ chế, kiểm tra [workflow SDD](../../.specify/workflows/speckit/workflow.yml), [hướng dẫn implement](../../.agents/skills/speckit-implement/SKILL.md) và cấu hình hoặc dấu vết của phiên nếu có.

## Giai đoạn 1 — Chuẩn bị

- [X] T001 Tạo khung tiếng Việt với hai mục ca lịch sử, một bảng đối chiếu có cột nhận diện ca và một mục kết luận chung trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng `data-model.md` cho `Ca lịch sử.Tên ca`.

## Giai đoạn 2 — Nền tảng dùng chung

- [X] T002 Ghi quy ước truy nguồn, xác minh mốc, phân loại đối chiếu và ghi số liệu theo phạm vi ở đầu `specs/001-doi-chieu-spec-kit/report.md`. Áp dụng các quy tắc quan hệ và kiểm tra trong `data-model.md`.

## Giai đoạn 3 — US1 · Xác định phần việc chờ kiểm tra còn lặp lại (P1)

**Mục tiêu** — Tái dựng ca Codex spec 009 và xác định mức đáp ứng của Spec Kit đối với việc chờ và thu kết quả.

**Nghiệm thu độc lập** — Chỉ dùng mục Codex, các dòng đối chiếu của ca và nguồn tương ứng. Lần được từng lượt chờ, thu kết quả và dừng có bằng chứng. Mỗi kiểm tra có kết quả theo phạm vi hoặc lý do chưa xác minh, và mỗi hoạt động chờ có trạng thái đối chiếu kèm căn cứ.

- [X] T003 [US1] Ghi nguồn của hai lượt Codex spec 009 và giới hạn nguồn của ca trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng `data-model.md` cho `Ca lịch sử.spec/phase/task đã xác định`, `Ca lịch sử.lượt hoặc phiên liên quan` và `Ca lịch sử.giới hạn nguồn`.
- [X] T004 [US1] Dựng dòng thời gian cho lượt dừng do giới hạn sử dụng và lượt chờ kiểm tra sau đó trong `specs/001-doi-chieu-spec-kit/report.md`. Liên kết yêu cầu và phản hồi công cụ khi có căn cứ, ghi việc cần suy luận và giữ riêng các tín hiệu xung đột. Dùng `data-model.md` cho `Ca lịch sử.dòng thời gian`, `Sự kiện điều phối.Ca`, `Sự kiện điều phối.mốc thời gian hoặc thứ tự trong log`, `Sự kiện điều phối.lượt hoặc phiên`, `Sự kiện điều phối.spec/phase/task liên quan`, `Sự kiện điều phối.loại hoạt động`, `Sự kiện điều phối.trạng thái trước và sau`, `Sự kiện điều phối.phạm vi và kết quả kiểm tra nếu có`, `Sự kiện điều phối.nguồn` và `Sự kiện điều phối.căn cứ nối với các sự kiện hoặc trạng thái liên quan`.
- [X] T005 [US1] Tóm tắt việc còn mở, kiểm tra đang chạy nếu có, kết quả đã biết, tín hiệu đạt gate và lý do dừng xác định được của ca Codex trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng `data-model.md` cho `Ca lịch sử.kết quả kiểm tra hoặc tình trạng bàn giao`.
- [X] T006 [US1] Ghi số lượt đọc trạng thái theo từng công cụ, thời gian theo đồng hồ và giới hạn đo của ca Codex trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng quy tắc số liệu trong `data-model.md`, gồm cách ghi phần token điều phối và thời gian thao tác tay chưa đo được.
- [X] T007 [US1] Điền các dòng đối chiếu cho từng hoạt động chờ hoặc thu kết quả của Codex trong `specs/001-doi-chieu-spec-kit/report.md`. Kiểm tra điều kiện áp dụng trong ca và phạm vi gate của mỗi cơ chế. Dùng `data-model.md` cho `Nhận định đối chiếu.Hoạt động và sự kiện minh chứng`, `Nhận định đối chiếu.cơ chế Spec Kit và điều kiện áp dụng`, `Nhận định đối chiếu.trạng thái đáp ứng`, `Nhận định đối chiếu.nguồn hoặc điều kiện cần xác minh` và quy tắc ghi người thực hiện khi hữu ích.

## Giai đoạn 4 — US2 · Xác định điều kiện để tiếp tục hoặc bàn giao (P1)

**Mục tiêu** — Xác định trạng thái được mang sang và điều kiện để tiếp tục hoặc bàn giao T245–T246 giữa hai phiên Claude.

**Nghiệm thu độc lập** — Chỉ dùng mục Claude, các dòng đối chiếu của ca và nguồn tương ứng. Lần được việc còn mở, kiểm tra đang chạy hoặc đã xác minh và căn cứ nối sự kiện với đúng task hoặc phase. Xác định được thông tin mang sang, phần cần bổ sung, điều kiện tiếp tục hoặc bàn giao và căn cứ của khả năng lặp thao tác nếu được nêu.

- [X] T008 [US2] Ghi nguồn của hai phiên Claude T245–T246 và giới hạn nguồn của ca trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng `data-model.md` cho `Ca lịch sử.spec/phase/task đã xác định`, `Ca lịch sử.lượt hoặc phiên liên quan` và `Ca lịch sử.giới hạn nguồn`.
- [X] T009 [US2] Dựng dòng thời gian từ cuối phiên trước đến mốc tiếp tục và kết quả kiểm tra ở phiên sau trong `specs/001-doi-chieu-spec-kit/report.md`. Xác minh mối nối bằng định danh task hoặc phase và tiến độ hay kết quả. Ghi phạm vi kiểm tra và phần cần suy luận. Dùng `data-model.md` cho `Ca lịch sử.dòng thời gian` và toàn bộ trường của `Sự kiện điều phối` đã dẫn tại T004.
- [X] T010 [US2] Tóm tắt trạng thái bàn giao của Claude trong `specs/001-doi-chieu-spec-kit/report.md`, gồm việc còn mở, kiểm tra đang chạy, kết quả đã biết, lý do dừng nếu xác định được, thông tin mang sang, phần cần bổ sung và điều kiện tiếp tục hoặc bàn giao. Ghi khả năng lặp thao tác khi có căn cứ. Dùng `data-model.md` cho `Ca lịch sử.kết quả kiểm tra hoặc tình trạng bàn giao`.
- [X] T011 [US2] Ghi số lượt đọc trạng thái theo công cụ và khoảng thời gian theo đồng hồ của ca Claude nếu nguồn cho phép trong `specs/001-doi-chieu-spec-kit/report.md`. Dùng quy tắc số liệu trong `data-model.md` để ghi phạm vi và các chỉ số chưa đo được.
- [X] T012 [US2] Điền các dòng đối chiếu cho từng hoạt động tiếp tục hoặc bàn giao của Claude trong `specs/001-doi-chieu-spec-kit/report.md`. Kiểm tra dấu vết bàn giao hoặc cơ chế tiếp tục được dùng và điều kiện áp dụng. Dùng `data-model.md` cho toàn bộ trường của `Nhận định đối chiếu` đã dẫn tại T007.

## Giai đoạn 5 — US3 · Quyết định có nên thử wsx hay không (P2)

**Mục tiêu** — Đưa ra một quyết định chung dựa trên các dòng đối chiếu của cả hai ca.

**Nghiệm thu độc lập** — Lần theo các dòng đối chiếu được dẫn trong kết luận. Đề xuất thử wsx có khoảng trống đã xác minh, một bước thử tuần tự, tín hiệu nghiệm thu và điểm phê duyệt áp dụng. Kết luận dùng cơ chế hiện có dẫn cơ chế đã xác nhận, hoặc kết luận cần thêm bằng chứng nêu rõ bản ghi hay điều kiện cần xác minh.

- [X] T013 [US3] Tổng hợp căn cứ từ hai ca ở mục kết luận trong `specs/001-doi-chieu-spec-kit/report.md`. Chỉ rõ phần cơ chế hiện tại xử lý được, phần cần agent hoặc người phụ trách, và dòng đối chiếu làm căn cứ quyết định. Dùng `data-model.md` cho `Kết luận đánh giá.căn cứ từ bảng đối chiếu`.
- [X] T014 [US3] Viết một quyết định chung trong `specs/001-doi-chieu-spec-kit/report.md` theo FR-006. Nếu đề xuất thử wsx, áp dụng FR-007 và hiến chương, giữ quyền duyệt merge, deploy và xóa ở người có thẩm quyền. Dùng `data-model.md` cho `Kết luận đánh giá.Một quyết định chung cho cả hai ca`, `Kết luận đánh giá.cơ chế có thể dùng hoặc bằng chứng cần bổ sung`, `Kết luận đánh giá.khoảng trống đã xác minh`, `Kết luận đánh giá.một bước thử trong luồng tuần tự`, `Kết luận đánh giá.tín hiệu nghiệm thu` và `Kết luận đánh giá.điểm phê duyệt áp dụng`.

## Giai đoạn 6 — Hoàn thiện và rà soát

- [X] T015 Rà soát hai ca theo SC-001 và SC-002 trong `specs/001-doi-chieu-spec-kit/report.md`. Kiểm tra dẫn nguồn, mốc chưa xác minh, tín hiệu xung đột, phạm vi kiểm tra và độ bao phủ của bảng đối chiếu.
- [X] T016 Rà soát giới hạn số liệu và quyết định chung theo SC-003, SC-004 và hướng dẫn nghiệm thu trong `specs/001-doi-chieu-spec-kit/report.md`. Sửa các số đếm thiếu phạm vi, chỉ số thiếu chú thích hoặc kết luận vượt quá căn cứ.

## Phụ thuộc và thứ tự thực hiện

- T001 → T002 → US1 (T003–T007) → US2 (T008–T012) → US3 (T013–T014) → Hoàn thiện (T015–T016).
- US1 và US2 dùng chung khung báo cáo và có thể nghiệm thu riêng. Thứ tự ghi hai ca giúp tránh sửa cùng tệp trong cùng thời điểm.
- US3 cần bảng đối chiếu của cả US1 và US2. Trong mỗi giai đoạn, thực hiện theo thứ tự mã tác vụ.

## Cơ hội đọc nguồn song song

Các tác vụ checklist được thực hiện tuần tự vì cùng dùng một tệp đích. Khi chuẩn bị nội dung, có thể đọc đối chiếu các nguồn độc lập cùng lúc.

- **US1** — Đọc hai lượt Codex spec 009, sau đó tổng hợp vào dòng thời gian.
- **US2** — Đọc mốc dừng phiên trước và kết quả phiên sau, sau đó kiểm tra căn cứ nối phiên.
- **US3** — Kiểm tra riêng dẫn chứng Codex và Claude trước khi viết quyết định chung.

## Chiến lược thực hiện

1. Hoàn thành T001–T007 và nghiệm thu riêng ca Codex để có bản đọc MVP.
2. Thêm ca Claude và nghiệm thu riêng trạng thái bàn giao cùng các dòng đối chiếu liên quan.
3. Viết quyết định chung từ hai ca, rồi rà soát theo hướng dẫn nghiệm thu để hoàn tất báo cáo.

## Phase 7: Convergence

- [X] T017 Khôi phục bảng đối chiếu Markdown trong `specs/001-doi-chieu-spec-kit/report.md` bằng cách giữ tiêu đề, hàng phân cách và mọi hàng Codex, Claude liền nhau. Kiểm tra khi hiển thị rằng tất cả các hàng nằm trong cùng một bảng, theo T001 và SC-002 (partial).
- [X] T018 Bổ sung trong `specs/001-doi-chieu-spec-kit/report.md` nhận định về việc Claude chờ và đọc trạng thái trong từng phiên, gồm Read và Monitor theo dõi job A1, các lần đọc output job A2 và lệnh chờ bị chặn. Với mỗi hoạt động, ghi cơ chế, mức đáp ứng và căn cứ từ log hoặc điều kiện cần xác minh, theo FR-002, SC-002 và T012 (partial).
- [X] T019 Đối chiếu trong `specs/001-doi-chieu-spec-kit/report.md` khả năng dùng bước shell và checkpoint của Spec Kit đã được mô tả trong nguồn lưu với việc chờ benchmark và phục hồi của ca Codex. Ghi điều kiện áp dụng, dấu vết cấu hình hoặc thực thi đã xác minh và bằng chứng còn thiếu. Cập nhật kết luận thử wsx dựa trên mức đáp ứng xác minh được, theo FR-002, FR-006, T007 và T014 (partial).
