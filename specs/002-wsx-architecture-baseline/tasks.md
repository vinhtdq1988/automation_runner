---
description: "Danh sách công việc cho tài liệu kiến trúc và baseline của wsx"
---

# Công việc triển khai tài liệu kiến trúc và baseline cho wsx

Đầu vào gồm [kế hoạch](plan.md), [đặc tả](spec.md), [nghiên cứu thiết kế](research.md), [mô hình dữ liệu](data-model.md), [hợp đồng adapter](contracts/runner-adapter.md) và [hướng dẫn nghiệm thu](quickstart.md).

Đường dẫn trong từng công việc tính từ thư mục gốc của repo. Nhãn `[US1]` đến `[US3]` tương ứng với ba kịch bản trong đặc tả. Nhãn `[P]` đánh dấu công việc có thể chạy đồng thời với công việc trên tệp khác sau khi hoàn thành các tiền đề trong mục phụ thuộc. Nghiệm thu bằng cách đọc tài liệu và đối chiếu nguồn theo `quickstart.md`.

## Giai đoạn 1 — Chuẩn bị

- [X] T001 Tạo khung Markdown tiếng Việt tại `specs/002-wsx-architecture-baseline/architecture.md` và `specs/002-wsx-architecture-baseline/baseline.md` theo cấu trúc bàn giao trong `plan.md`. Đặt các mục kiến trúc, luồng điều phối và điều kiện xem xét thử nghiệm trong tệp thứ nhất, rồi tạo các mục ca Codex, ca Claude và đối chiếu cơ chế trong tệp thứ hai.

## Giai đoạn 2 — Nền tảng

- [X] T002 [P] Ghi căn cứ và phạm vi của kiến trúc đề xuất trong `specs/002-wsx-architecture-baseline/architecture.md`. Dẫn hiến chương cho ràng buộc vận hành, `idea.txt` cho bối cảnh và lộ trình, YAML SDD hiện có cho hành vi của kit và hợp đồng adapter cho luồng đề xuất.
- [X] T003 [P] Ghi quy ước truy nguồn trong `specs/002-wsx-architecture-baseline/baseline.md`. Dẫn mục “Quy ước đọc và đối chiếu” trong `specs/001-doi-chieu-spec-kit/report.md`, giới thiệu cách tra mã C1/C2/A1/A2 và giải thích phạm vi của báo cáo tổng hợp và log gốc.

## Giai đoạn 3 — US1 · Rà soát kiến trúc dự kiến (P1, MVP)

**Mục tiêu** là mô tả vai trò, điểm kiểm tra và quyết định của runner từ lúc nhận tác vụ đến khi hoàn tất hoặc bàn giao. Phạm vi gồm FR-001 đến FR-003.

**Nghiệm thu độc lập** theo mục 1 của [hướng dẫn nghiệm thu](quickstart.md). Xác định vai trò, quyết định kế tiếp và bằng chứng lưu hoặc bàn giao cho đủ 5 tình huống gồm gate đạt, gate trượt vì lỗi chưa lặp y hệt khi còn trong mọi giới hạn, gate trượt vì lỗi lặp y hệt khi vẫn còn trong mọi giới hạn, chạm bất kỳ giới hạn nào và gián đoạn. Với lỗi lặp y hệt, xác nhận runner dừng và bàn giao. Kiểm tra thêm dấu hiệu treo của đúng phiên hoặc job, căn cứ để chờ, thử lại an toàn hoặc bàn giao, cùng các điểm phê duyệt và điều kiện mở rộng song song.

- [X] T004 [P] [US1] Mô tả mục đích và trách nhiệm của runner, kit, AI và người phụ trách trong `specs/002-wsx-architecture-baseline/architecture.md`. Minh họa một luồng tuần tự theo `contracts/runner-adapter.md` và YAML SDD, gồm các trao đổi khai báo, khởi động, theo dõi, kiểm tra, duyệt và bàn giao. Giải thích cách thay kit qua cùng hợp đồng và cách gán một bước cần suy luận cho mỗi phiên AI. Áp dụng các trường `Tác vụ.Mã`, `Tác vụ.phạm vi`, `Tác vụ.kit và adapter áp dụng`, `Tác vụ.người phụ trách`, `Bước.Mã`, `Bước.vị trí trong luồng`, `Bước.vai trò thực hiện`, `Bước.cách gọi`, `Bước.đầu ra mong đợi và tiêu chí gate áp dụng` trong [data-model.md](data-model.md#tác-vụ-bước-và-lượt-chạy).
- [X] T005 [US1] Viết luồng chọn bước, mở phiên, theo dõi, chờ, thu đầu ra và chạy gate theo đúng phạm vi trong `specs/002-wsx-architecture-baseline/architecture.md`. Chỉ ra checkpoint sau từng bước và quyết định chọn bước kế tiếp hoặc hoàn tất khi gate đạt. Với phiên có dấu hiệu treo khi tác vụ còn trong mọi giới hạn, ghi mốc tiến độ cuối, tín hiệu trạng thái và định danh đúng phiên hoặc job. Mô tả căn cứ để chờ hợp lệ, xác nhận phiên kết thúc hoặc đã dừng an toàn trước khi chạy gate, thử lại an toàn theo quy tắc gate trượt ở T006 hoặc bàn giao khi thiếu căn cứ. Mô tả dữ liệu checkpoint và phiên theo `Lượt chạy.Mã lượt`, `Lượt chạy.mã tác vụ`, `Lượt chạy.bước hiện tại`, `Lượt chạy.trạng thái`, `Lượt chạy.phần giới hạn đã dùng`, `Lượt chạy.vị trí trạng thái đã lưu`, `Lượt chạy.nhật ký và đầu ra`, `Lần thử.Mã lần thử`, `Lần thử.lượt và bước`, `Lần thử.phiên hoặc job nếu có`, `Lần thử.dấu hiệu tiến độ`, `Lần thử.mốc bắt đầu/kết thúc có căn cứ`, `Lần thử.tham chiếu đầu ra`, `Lần thử.kết quả gate`, `Kết quả gate.Tham chiếu gate`, `Kết quả gate.phạm vi`, `Kết quả gate.kết luận đạt/trượt/chưa xác minh` và `Kết quả gate.bằng chứng` trong [data-model.md](data-model.md#tác-vụ-bước-và-lượt-chạy).
- [X] T006 [US1] Viết các nhánh gate trượt trong `specs/002-wsx-architecture-baseline/architecture.md`. Mô tả cách lưu căn cứ đối chiếu với lỗi đã ghi. Runner chỉ lọc nhật ký và mở lần thử mới cho cùng bước nếu lỗi chưa lặp y hệt và tác vụ còn trong mọi giới hạn. Mô tả nhánh dừng và bàn giao khi lỗi lặp y hệt dù còn trong mọi giới hạn, hoặc khi tác vụ chạm bất kỳ giới hạn nào. Áp dụng `Tác vụ.giới hạn thử lại/thời gian/chi phí`, `Kết quả gate.dấu vết so sánh với lỗi đã ghi và lỗi đã lọc khi trượt`, `Bàn giao.Mã lượt và bước`, `Bàn giao.lần thử hoặc job`, `Bàn giao.lý do dừng`, `Bàn giao.kết quả đã xác minh`, `Bàn giao.việc còn mở`, `Bàn giao.rủi ro khi chạy lại` và `Bàn giao.người tiếp nhận và việc cần duyệt` trong [data-model.md](data-model.md#tác-vụ-bước-và-lượt-chạy).
- [X] T007 [US1] Viết luồng phục hồi sau gián đoạn trong `specs/002-wsx-architecture-baseline/architecture.md`. Lần theo checkpoint, mức tiêu thụ đã lưu, định danh lượt/lần thử/job và phạm vi đầu ra để xác định căn cứ dùng kết quả đã xác minh, chờ đúng job, chạy lại gate an toàn trong giới hạn hoặc bàn giao cùng phần chưa xác minh. [Chuyển trạng thái dự kiến](data-model.md#chuyển-trạng-thái-dự-kiến)
- [X] T008 [US1] Gắn ràng buộc hiến chương vào các điểm quyết định trong `specs/002-wsx-architecture-baseline/architecture.md`. Phân định gate duyệt spec/plan, gate kỹ thuật và quyền duyệt merge, deploy hoặc xóa. Mô tả quyền tối thiểu của agent, gate ngoài worktree với quyền sửa bị loại trừ, và điều kiện mở rộng gồm worktree riêng, `max_sessions` và tác vụ tiền đề đạt gate rồi được merge vào nhánh cơ sở trước khi mở phiên phụ thuộc. [Hiến chương](../../.specify/memory/constitution.md)

## Giai đoạn 4 — US2 · Đối chiếu baseline từ các ca đã ghi nhận (P2)

**Mục tiêu** là tra được dữ liệu điều phối, kết quả kiểm tra và tình trạng bàn giao của hai ca theo đúng phạm vi bằng chứng. Phạm vi gồm FR-004 và FR-005.

**Nghiệm thu độc lập** theo mục 2 của [hướng dẫn nghiệm thu](quickstart.md). Tra nguồn của cả 2 ca. Đối chiếu đơn vị, phạm vi và căn cứ của 100% số lượt và khoảng thời gian được báo cáo. Kiểm tra trạng thái và lý do của mọi phép đo thiếu dữ liệu. Từ lượt `Bash` bị chặn, lần đến AĐ8, cơ chế chờ theo sự kiện được gợi ý và bằng chứng còn thiếu để xác nhận việc thu kết quả đúng job.

- [X] T009 [P] [US2] Soạn ca Codex spec 009 trong `specs/002-wsx-architecture-baseline/baseline.md` từ C1 và C2 trong `specs/001-doi-chieu-spec-kit/report.md`. Ghi hoạt động chờ build, test và benchmark, các số đếm `exec`, `write_stdin` và `wait`, cùng mốc UTC theo từng phạm vi. Truy riêng bằng chứng build thoát 0, điểm dừng vì giới hạn sử dụng và kết quả implement tổng hợp ở C2.
- [X] T010 [US2] Soạn ca Claude T245–T246 trong `specs/002-wsx-architecture-baseline/baseline.md` từ A1 và A2 trong `specs/001-doi-chieu-spec-kit/report.md`. Ghi `Read`, `Monitor` và `Bash` theo phạm vi, gộp bản ghi cùng ID và ghi riêng lượt ghép `sleep 45` với đọc đầu ra bị chặn ở A2:289–290. Đối chiếu sáu lượt đọc đầu ra của `b74xve5jv`, gồm lượt cuối thu `DONE` ở A2:311–312. Đối chiếu mốc Phase 7, mốc ghi kết quả A2 và khoảng A1 → A2, rồi ghi riêng tình trạng checkbox, phép đo SC-007 và nghiệm thu bằng người còn mở.
- [X] T011 [US2] Chuẩn hóa hai ca trong `specs/002-wsx-architecture-baseline/baseline.md` bằng liên kết đến mục báo cáo và tham chiếu dòng nguồn cho từng kết quả. Áp dụng quy tắc giữ riêng các loại số đếm có thể chồng lấn và các tín hiệu có mức xác minh khác nhau. Giải thích giới hạn của thời gian theo đồng hồ và lý do token điều phối, thời gian thao tác tay chưa đo được. Áp dụng các trường `Ca lịch sử.Mã ca`, `Ca lịch sử.spec/phase/task`, `Ca lịch sử.nguồn`, `Ca lịch sử.phạm vi bắt đầu và kết thúc`, `Quan sát.Mã nguồn và vị trí`, `Quan sát.lượt hoặc job nếu biết`, `Quan sát.thời điểm hoặc thứ tự`, `Quan sát.loại hoạt động`, `Quan sát.trạng thái`, `Quan sát.phạm vi`, `Quan sát.mức xác minh`, `Phép đo.Chỉ số`, `Phép đo.giá trị`, `Phép đo.đơn vị`, `Phép đo.công cụ`, `Phép đo.phạm vi`, `Phép đo.cách đếm hoặc mốc đầu/cuối và nguồn` trong [data-model.md](data-model.md#ca-và-quan-sát-baseline).
- [X] T012 [US2] Tổng hợp mức đáp ứng của cơ chế hiện có trong `specs/002-wsx-architecture-baseline/baseline.md` theo bảng CĐ1–CĐ6 và AĐ1–AĐ8 trong `specs/001-doi-chieu-spec-kit/report.md`. Nêu bằng chứng còn thiếu về tự chờ, phục hồi cùng lượt hoặc job và bàn giao, gắn với cấu hình, kết quả hoặc mốc trạng thái cần tra. Dẫn từ số liệu lệnh bị chặn đến AĐ8. Ghi hai cơ chế được gợi ý gồm `Monitor` theo điều kiện quan sát được và thông báo hoàn tất lệnh nền, cùng dấu vết sự kiện và bản ghi thu kết quả qua sự kiện cần có cho đúng job `b74xve5jv`. Áp dụng `Đối chiếu cơ chế.Hoạt động quan sát`, `Đối chiếu cơ chế.cơ chế được áp dụng hoặc gợi ý`, `Đối chiếu cơ chế.điều kiện áp dụng`, `Đối chiếu cơ chế.mức đáp ứng`, `Đối chiếu cơ chế.bằng chứng hiện có và bằng chứng còn thiếu` trong [data-model.md](data-model.md#ca-và-quan-sát-baseline).

## Giai đoạn 5 — US3 · Xác định điều kiện xem xét thử nghiệm (P3)

**Mục tiêu** là dẫn từ phần điều phối còn lặp và giới hạn bằng chứng đến điều kiện xem xét một thử nghiệm Spec Kit tuần tự. Phạm vi gồm FR-006.

**Nghiệm thu độc lập** theo mục 3 của [hướng dẫn nghiệm thu](quickstart.md). Trong một lượt rà soát, lần theo các liên kết để xác định ít nhất một hoạt động còn lặp, một giới hạn bằng chứng, các điều kiện cần xác minh và người giữ quyền phê duyệt. Kiểm tra phạm vi một kit tuần tự và các hạng mục thuộc lộ trình sau thử nghiệm.

- [X] T013 [US3] Soạn mục xem xét thử nghiệm trong `specs/002-wsx-architecture-baseline/architecture.md` dựa trên kết luận `needs-clarification` và các dẫn chiếu sang `baseline.md`. Nêu phạm vi một adapter Spec Kit chạy tuần tự, điều kiện xác nhận việc còn lặp sau khi áp dụng cơ chế hiện có, bằng chứng gắn kết quả hoặc bàn giao với đúng lượt và quyền duyệt của người phụ trách. Dẫn CĐ1/AĐ7 cho việc đọc lặp, CĐ5 cho nhật ký bước shell cùng mã thoát và kết quả theo hash, CĐ6/AĐ2/AĐ6 cho checkpoint, dấu vết resume hoặc kết thúc đúng job, và AĐ4 cho việc còn mở. Đưa chạy song song, nhiều kit, phụ thuộc giữa tác vụ và dashboard vào lộ trình sau thử nghiệm.
- [X] T014 [US3] Thêm dẫn chiếu từ phần khoảng trống bằng chứng trong `specs/002-wsx-architecture-baseline/baseline.md` về mục xem xét thử nghiệm trong `architecture.md`. Xác nhận từng điều kiện tham chiếu đúng ca, cơ chế và bằng chứng cần bổ sung để người phụ trách có thể truy cả hai chiều.

## Giai đoạn 6 — Hoàn thiện và nghiệm thu chung

- [X] T015 [P] Rà soát và sửa dẫn chiếu, thuật ngữ, phân vai và các điểm phê duyệt trong `specs/002-wsx-architecture-baseline/architecture.md` theo FR-001 đến FR-003, FR-006 và hiến chương.
- [X] T016 [P] Rà soát và sửa dẫn chiếu nguồn, cách dùng đơn vị, nhãn xác minh và giới hạn kết luận trong `specs/002-wsx-architecture-baseline/baseline.md` theo FR-004 đến FR-006 và phạm vi của hai ca.
- [X] T017 Chạy lệnh PowerShell và thực hiện cả ba kịch bản trong `specs/002-wsx-architecture-baseline/quickstart.md`. Mở liên kết và kiểm tra mốc mục trong `specs/002-wsx-architecture-baseline/architecture.md` và `specs/002-wsx-architecture-baseline/baseline.md`. Sửa các điểm chưa đạt trong hai tệp rồi kiểm lại SC-001 đến SC-003.

## Phụ thuộc và thứ tự thực hiện

- Giai đoạn 1 → Giai đoạn 2 → US1 và US2 → US3 → Giai đoạn 6.
- Sau T001, T002 và T003 có thể làm đồng thời. Hoàn thành cả hai trước khi bắt đầu US1 hoặc US2.
- US1 có thể hoàn thành và nghiệm thu từ kiến trúc cùng hiến chương. Thực hiện T004 → T005 → T006 → T007 → T008.
- US2 có thể hoàn thành và nghiệm thu từ baseline cùng báo cáo đối chiếu. Thực hiện T009 → T010 → T011 → T012.
- US3 dùng luồng và ràng buộc đã soạn ở US1, cùng số liệu và khoảng trống bằng chứng ở US2. Thực hiện T013 → T014 sau khi hoàn thành cả hai kịch bản.
- Sau T014, T015 và T016 có thể chạy đồng thời. T017 cần cả hai hoàn tất.

## Ví dụ thực hiện song song

- **US1** — Sau giai đoạn nền tảng, thực hiện T004 trên `architecture.md` đồng thời với T009 của US2 trên `baseline.md`. Các công việc tiếp theo trong US1 cùng sửa `architecture.md` và đi theo thứ tự ghi trên.
- **US2** — Thực hiện T009 trên `baseline.md` trong khi người soạn kiến trúc thực hiện T004. Tiếp tục T010 đến T012 trên baseline trong khi US1 tiến hành nhánh của mình.
- **US3** — T013 tạo đích liên kết mà T014 cần. Có thể rà soát độc lập hai tài liệu ở T015 và T016 ngay sau T014.

## Chiến lược bàn giao

1. **MVP** — Hoàn thành phần chuẩn bị, nền tảng và US1. Dùng mục 1 của `quickstart.md` để nghiệm thu 5/5 tình huống trước khi dùng tài liệu kiến trúc để rà soát.
2. **Bổ sung baseline** — Bàn giao US2 khi người đọc có thể tra cả hai ca và mọi số liệu hoặc khoảng trống theo mục 2 của `quickstart.md`.
3. **Tích hợp điều kiện xem xét thử nghiệm** — Bổ sung US3 sau khi có cả kiến trúc và baseline. Hoàn thiện liên kết và nghiệm thu toàn bộ theo `quickstart.md`.
