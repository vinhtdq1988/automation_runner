---
description: "Danh sách công việc triển khai runner wsx tuần tự"
---

# Công việc triển khai runner wsx tuần tự

**Đầu vào** — [Kế hoạch](plan.md), [đặc tả](spec.md), [nghiên cứu](research.md), [mô hình dữ liệu](data-model.md), [hợp đồng CLI](contracts/cli.md), [hợp đồng adapter và môi trường thực thi](contracts/runner-adapter.md), [hướng dẫn nghiệm thu](quickstart.md) và [hiến chương](../../.specify/memory/constitution.md).

**Kiểm thử** — Viết sau phần triển khai tương ứng. Dùng fixture cho SC-001 đến SC-009 và kiểm tra cách ly ở cấp hệ điều hành trên Linux.

**Định dạng** — `- [ ] T### [P] [US#] Mô tả và đường dẫn`. `[P]` có thể thực hiện đồng thời với công việc cùng nhóm sau khi các tiền đề đã hoàn thành. Đường dẫn mã và kiểm thử tính từ gốc repo.

## Giai đoạn 1 — Thiết lập dự án

**Mục đích** — Chuẩn bị gói Python và các điểm vào cho mã và fixture.

- [X] T001 Khai báo gói Python 3.12, cấu trúc `src`, lệnh `wsx` qua `wsx.cli:main`, phụ thuộc PyYAML và nhóm `[test]` với pytest trong `pyproject.toml`.
- [X] T002 Tạo cấu trúc gói cho runner, adapter, gate và fixture trong `src/wsx/__init__.py`, `src/wsx/adapters/__init__.py`, `src/wsx/gates/__init__.py`, `tests/__init__.py` và `tests/fixtures/__init__.py`.

## Giai đoạn 2 — Nền tảng dùng chung

**Mục đích** — Xác lập phạm vi tin cậy, hợp đồng thực thi và lưu trữ bền vững trước khi điều phối.

- [X] T003 [P] Đọc JSON tác vụ phiên bản 1, từ chối đầu vào có khóa `depends_on` với lý do phụ thuộc liên tác vụ chưa được hỗ trợ, phân giải hồ sơ đã đăng ký và kiểm tra Git/worktree/base commit cùng phạm vi đường dẫn trước khi khóa cấu hình cho lượt trong `src/wsx/config.py`. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Tác vụ.task_id`, `Tác vụ.mô tả và phạm vi`, `Tác vụ.repo/worktree`, `Tác vụ.commit cơ sở`, `Tác vụ.vùng ghi theo bước`, `Tác vụ.đường dẫn feature`, `Tác vụ.chủ sở hữu`, `Tác vụ.khóa công khai tin cậy`, `Tác vụ.giới hạn thử lại, thời gian và chi phí` và `Tác vụ.hồ sơ thực thi`. FR-001, FR-004, FR-005, FR-010.
- [X] T004 [P] Định nghĩa hợp đồng adapter và khai báo đã giải quyết trong `src/wsx/adapters/base.py`. Kiểm tra vai trò, lệnh, đầu ra, gate, chính sách quyền và liên kết hash cấu hình theo hợp đồng runner–adapter. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Khai báo bước.step_id`, `Khai báo bước.thứ tự`, `Khai báo bước.vai trò`, `Khai báo bước.skill hoặc đầu vào duyệt`, `Khai báo bước.danh sách đầu ra`, `Khai báo bước.gate_id và phiên bản gate` (gồm `Khai báo bước.gate_id`), `Khai báo bước.chính sách quyền` và `Khai báo bước.thời hạn im lặng`. FR-002, FR-003.
- [X] T005 [P] Xây kho SQLite với rollback journal và `synchronous=EXTRA` trong `src/wsx/state.py`. Dùng giao dịch ngắn cho cập nhật checkpoint, sự kiện và bộ đếm liên quan, đồng thời chỉ ghi tham chiếu bằng chứng sau khi bằng chứng đã bền vững. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Lượt chạy.run_id`, `Lượt chạy.tác vụ`, `Lượt chạy.phiên bản hồ sơ adapter`, `Lượt chạy.trạng thái`, `Lượt chạy.bước hiện tại`, `Lượt chạy.số phiên thử lại đã xác nhận`, `Lượt chạy.thời gian và chi phí đã xác minh`, `Lượt chạy.khoản giữ chỗ còn mở`, `Lượt chạy.mốc cuối`, `Checkpoint và sự kiện.run_id`, `Checkpoint và sự kiện.sequence`, `Checkpoint và sự kiện.trạng thái`, `Checkpoint và sự kiện.bước/lần thử hiện tại`, `Checkpoint và sự kiện.bộ đếm`, `Checkpoint và sự kiện.tham chiếu quyết định và bằng chứng` và `Checkpoint và sự kiện.thời điểm ghi`. FR-001, FR-007, FR-008.
- [X] T006 [P] Xây khóa hệ điều hành theo mã lượt trên Windows và Linux trong `src/wsx/run_lock.py`. Cho phép đọc snapshot trạng thái khi khóa bận và giữ khóa xuyên suốt lời gọi có tác động ngoài SQLite. Áp dụng quan hệ khóa của `Lượt chạy.run_id` trong [data-model.md](data-model.md#bản-ghi). FR-007.
- [X] T007 [P] Định nghĩa giao diện JSON phiên bản 1 trong `src/wsx/supervisor.py` cho `capabilities`, `prepare`, `start`, `observe`, `stop` và `reconcile` theo hợp đồng. Xác định trạng thái chưa xác minh, định danh, số thứ tự, bằng chứng, thời hạn phản hồi và ràng buộc biên nhận chuẩn bị vào lời gọi mở phiên. Chọn bộ giám sát từ hồ sơ tin cậy. FR-001, FR-003, FR-007, FR-011.
- [X] T008 Mở rộng `src/wsx/state.py` để lưu khai báo đã giải quyết theo lượt, cấp riêng mã thao tác phiên và gate, lưu ý định trước lời gọi và gắn biên nhận theo mã. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Lần thử và ý định.attempt_id`, `Lần thử và ý định.lượt`, `Lần thử và ý định.bước`, `Lần thử và ý định.số thứ tự tại bước`, `Lần thử và ý định.trạng thái`, `Lần thử và ý định.mã thao tác duy nhất`, `Lần thử và ý định.biên nhận bắt đầu hoặc vắng mặt`, `Lần thử và ý định.mã job và mã phiên`, `Lần thử và ý định.lần tiến độ cuối`, `Lần thử và ý định.chứng cứ dừng`, `Lần thử và ý định.dấu vết chi phí` và `Lần thử và ý định.tham chiếu đầu ra`. FR-002, FR-003, FR-007.
- [X] T009 Xây bộ đếm thời gian hoạt động và sổ chi phí trong `src/wsx/limits.py`. Kiểm tra năng lực và ngân sách trước khi mở phiên, hỗ trợ đo trong lúc chạy hoặc giữ chỗ theo trần đã xác minh, thu tổng thực tế để giải phóng phần còn lại và tính thời hạn theo ngân sách tại mọi điểm chờ. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Mức tiêu thụ.Khoảng hoạt động segment_id` (gồm `Mức tiêu thụ.segment_id`), `Mức tiêu thụ.đồng hồ đơn điệu`, `Mức tiêu thụ.mốc và nguồn xác minh`, `Mức tiêu thụ.số nanô giây đã cộng`, `Mức tiêu thụ.khoản giữ chỗ chi phí`, `Mức tiêu thụ.nguồn đo`, `Mức tiêu thụ.mã biên nhận/mốc đơn điệu của sổ chi phí và tổng theo lần thử`. FR-001, FR-007.
- [X] T010 Ghi và đọc bàn giao theo lịch sử lượt trong `src/wsx/handoff.py`, liên kết bằng chứng gốc và phân biệt lý do thiếu bằng chứng để khôi phục có kiểm soát. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Bàn giao.handoff_id`, `Bàn giao.lượt/bước/lần thử`, `Bàn giao.job và phiên nếu biết`, `Bàn giao.trạng thái gần nhất`, `Bàn giao.lý do`, `Bàn giao.mức tiêu thụ`, `Bàn giao.kết quả đã xác minh`, `Bàn giao.mục còn mở`, `Bàn giao.rủi ro khi chạy lại`, `Bàn giao.người nhận và yêu cầu bổ sung`. FR-007, FR-008.

## Giai đoạn 3 — US1 Điều phối một tác vụ Spec Kit (P1)

**Mục tiêu** — Chạy đủ sáu bước theo adapter, tự thu kết quả của bốn phiên và duyệt đúng phiên bản tại hai điểm duyệt.

**Nghiệm thu độc lập** — Chạy lượt CLI qua sáu bước, bốn phiên tự thu kết quả, bốn gate và hai quyết định duyệt truy được về đúng phiên bản. Dùng ca riêng cho đầu ra sai, tác vụ có `depends_on`, bản làm việc thay đổi sau duyệt, snapshot không thể xác minh và cả ba kết quả gate trên bản sửa đổi tại mỗi điểm duyệt. Hồ sơ cách ly ở T040 nghiệm thu thao tác xóa ngay trong vùng được ghi. SC-001, SC-004 đến SC-009.

- [X] T011 [P] [US1] Đọc an toàn `.specify/workflows/speckit/workflow.yml` từ nguồn tin cậy và kiểm tra schema, mã bước duy nhất, thứ tự, vai trò, tham chiếu và biểu thức được hỗ trợ trong `src/wsx/adapters/speckit.py`. Ánh xạ sáu bước vào hợp đồng chung, gồm hai quyết định duyệt, bốn skill Codex và các bộ đầu vào đã duyệt của `plan` và `tasks` theo hợp đồng adapter. FR-002, FR-003, FR-011.
- [X] T012 [P] [US1] Thu đầu ra đã đối chiếu nguồn gốc và phạm vi vào kho do runner kiểm soát trong `src/wsx/snapshots.py`. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Snapshot đầu ra.snapshot_id`, `Snapshot đầu ra.lượt/bước/lần thử`, `Snapshot đầu ra.manifest chuẩn hóa`, `Snapshot đầu ra.SHA-256`, `Snapshot đầu ra.phạm vi`, `Snapshot đầu ra.vị trí bản sao chỉ đọc` và `Snapshot đầu ra.tham chiếu nguồn và nguồn gốc revision nếu có`. FR-003, FR-004, FR-005, FR-009.
- [X] T013 [P] [US1] Xây hộp yêu cầu ký trong `src/wsx/reviews.py`. Dùng OpenSSH namespace `wsx-control`, kiểm tra đúng byte JSON, người ký, đích, phiên bản và hash bằng chứng, rồi ghi nhận yêu cầu idempotent. Cung cấp thao tác áp dụng quyết định một lần dưới khóa điều phối. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Điểm duyệt và quyết định.review_id`, `Điểm duyệt và quyết định.lượt`, `Điểm duyệt và quyết định.bước duyệt`, `Điểm duyệt và quyết định.snapshot và hash phiên bản`, `Điểm duyệt và quyết định.danh tính người phụ trách`, `Điểm duyệt và quyết định.định danh yêu cầu`, `Điểm duyệt và quyết định.chữ ký`, `Điểm duyệt và quyết định.quyết định`, `Điểm duyệt và quyết định.lý do tùy chọn và thời điểm`. FR-005, FR-007.
- [X] T014 [US1] Xây lời gọi gate tin cậy ngoài worktree và ghi biên nhận vào kho bảo vệ trong `src/wsx/gates/execution.py`. Đối chiếu kết quả với ý định, loại đầu vào, phiên bản gate, snapshot hoặc bằng chứng về tình trạng đầu ra. Hỗ trợ theo dõi có thời hạn và tham chiếu khoảng byte của lỗi. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Kết quả gate.gate_execution_id`, `Kết quả gate.mã thao tác`, `Kết quả gate.định danh và phiên bản gate`, `Kết quả gate.lượt/bước/lần thử`, `Kết quả gate.loại đầu vào`, `Kết quả gate.hash snapshot nếu có`, `Kết quả gate.kết luận`, `Kết quả gate.kết quả kiểm tra`, `Kết quả gate.tham chiếu bằng chứng` và `Kết quả gate.trạng thái dừng`. FR-004, FR-007, FR-009, FR-012, FR-013.
- [X] T015 [US1] Cài gate đặc tả và kế hoạch trong `src/wsx/gates/documents.py`. Kiểm tra tiêu đề bắt buộc kể cả tiếng Việt, vị trí và nguồn gốc đầu vào, bộ tệp kế hoạch và hợp đồng theo hồ sơ. Với kế hoạch, đối chiếu snapshot spec đã duyệt qua biên nhận đầu vào của lần thử gốc, kể cả khi gate kiểm tra ứng viên sửa đổi. FR-004, FR-009, FR-011, FR-012.
- [X] T016 [US1] Cài gate danh sách công việc trong `src/wsx/gates/tasks.py`. Đối chiếu toàn bộ đầu vào đã duyệt với hash và biên nhận chuẩn bị của lần thử do runner lưu. Kiểm tra tiền đề bắt buộc, mã duy nhất, tham chiếu yêu cầu, đường dẫn nằm trong phạm vi và đồ thị phụ thuộc có thể đọc tự động, gồm đích tồn tại và chu trình. FR-004, FR-009, FR-011.
- [X] T017 [US1] Cài gate triển khai trong `src/wsx/gates/implementation.py`. Đối chiếu bản thay đổi với commit cơ sở, chặn đường dẫn thoát phạm vi và xóa nguồn được bảo vệ, gửi đúng snapshot chỉ đọc để worker chạy bộ kiểm tra do hồ sơ tin cậy khai báo, rồi xác minh kết quả trước khi ghi kết luận. FR-004, FR-005, FR-009.
- [X] T018 [US1] Xây vòng lặp chung trong `src/wsx/runner.py`. Ghi checkpoint trước tác động ngoài và sau mỗi kết quả, giao đúng một bước cho mỗi phiên, tự thu đầu ra khi phiên kết thúc và chuyển bước khi gate đạt đã được lưu. Kiểm tra quyền và chi phí trước khi mở phiên, theo dõi ngân sách trong mọi điểm chờ, ghi bàn giao khi chạm giới hạn hoặc thiếu căn cứ. Với mỗi lần mở `plan` hoặc `tasks`, kể cả thử lại, xác minh quyết định và snapshot đã duyệt, gọi `prepare` rồi đối chiếu biên nhận chỉ đọc ở đúng đường dẫn Spec Kit. Gắn biên nhận với lời gọi mở phiên và bàn giao trước khi mở nếu không xác minh hoặc cấp được nội dung. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Đầu vào đã duyệt.operation_id`, `Đầu vào đã duyệt.danh sách quyết định duyệt và hash snapshot`, `Đầu vào đã duyệt.manifest tệp tại đường dẫn quy ước` và `Đầu vào đã duyệt.biên nhận kiểm tra vùng chỉ đọc`. FR-001, FR-002, FR-003, FR-004, FR-007, FR-008, FR-011.
- [X] T019 [US1] Nối luồng duyệt trong `src/wsx/runner.py` và lưu giao dịch trong `src/wsx/state.py`. Ràng buộc quyết định với đúng ứng viên, xác minh lại dưới khóa và ghi từ chối với lý do nếu có. Với `revise`, xác minh nguồn và phạm vi ứng viên, sau đó thu hồi đích cũ cùng giao dịch lưu ý định gate của bước gốc. Gate đạt cấp đúng một điểm duyệt mới, gate trượt giữ cùng bước và cấp đích chỉ nhận `revise`, gate chưa xác minh tạo bàn giao kèm bằng chứng thiếu. Chỉ quyết định duyệt hợp lệ mới chuyển bước và cả ba kết quả `revise` mở 0 phiên AI. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Yêu cầu sửa đổi.Định danh yêu cầu và đích hiện hành`, `Yêu cầu sửa đổi.lượt và bước duyệt`, `Yêu cầu sửa đổi.hash ứng viên`, `Yêu cầu sửa đổi.chứng cứ nguồn và phạm vi` và `Yêu cầu sửa đổi.gate_execution_id`. FR-004, FR-005, FR-007, FR-012.
- [X] T020 [US1] Nối `start`, `status`, `request` và `submit` trong `src/wsx/cli.py` theo hợp đồng CLI. Trả JSON và mã thoát theo hợp đồng, gồm mã `2` khi từ chối `depends_on` trước khi gọi mở phiên. Hỗ trợ xuất và nộp yêu cầu duyệt, từ chối hoặc sửa đổi với chữ ký và hash bằng chứng khi áp dụng. Hiển thị đích hiện tại, hash phiên bản, thao tác được phép, checkpoint, job, mức dùng và bàn giao. FR-001, FR-005, FR-007, FR-008, FR-010, FR-012.
- [X] T021 [US1] Tạo fixture trong `tests/fixtures/wsx_demo.py` với repo tạm có commit cơ sở, giám sát có biên nhận bền vững, gate, đồng hồ, chi phí điều khiển được, khóa duyệt thử nghiệm và trạng thái ngoài worktree. Mô phỏng `prepare` và ghi nội dung phiên đọc ở các đường dẫn Spec Kit để kiểm tra đầu vào đã duyệt. Cho phép nộp ứng viên vào từng điểm duyệt và điều khiển kết quả gate ứng viên. Cung cấp `--root` và `--scenario happy-path` theo `specs/003-wsx-sequential-runner/quickstart.md`. SC-001, SC-005, SC-008, SC-009.
- [X] T022 [P] [US1] Kiểm thử lượt CLI thành công và truy vết bằng chứng từ bốn gate, hai quyết định và bàn giao mẫu trong `tests/integration/test_workflow.py`. Gửi thêm tác vụ hợp lệ có `depends_on` và xác nhận mã `2`, lý do từ chối và 0 phiên AI. SC-001, SC-005, SC-007.
- [X] T023 [P] [US1] Kiểm thử duyệt và từ chối tại cả hai điểm, chữ ký sai người, bản cũ, phát lại và giới hạn quyền merge, deploy, xóa trong `tests/integration/test_reviews_and_permissions.py`. Với `plan` và `tasks`, sửa bản làm việc sau khi duyệt rồi đối chiếu nội dung phiên đọc theo manifest và xác nhận bàn giao trước khi mở nếu không xác minh được bản đã duyệt. Kiểm tra đủ sáu ca sửa đổi theo quickstart, gồm trạng thái đích, bằng chứng và 0 phiên AI trong lúc kiểm tra ứng viên. SC-004, SC-008, SC-009.
- [X] T024 [P] [US1] Kiểm thử bốn gate với spec thiếu mục, kế hoạch thiếu đầu ra, tasks sai phạm vi hoặc phụ thuộc, và kết quả kiểm tra của bản thay đổi khác trong `tests/integration/test_gates.py` theo SC-006.

## Giai đoạn 4 — US2 Xử lý lỗi, phiên treo và giới hạn (P1)

**Mục tiêu** — Thử lại an toàn tại cùng bước khi đủ căn cứ và lưu bàn giao có thể truy vết khi gặp điều kiện dừng.

**Nghiệm thu độc lập** — Chạy đủ 13 ca SC-002 bằng fixture theo quickstart, gồm ba tình huống phiên treo, các trường hợp lỗi mới và lỗi lặp, hết lượt thử lại, lần thử lại cuối đạt gate, chạm thời gian hoặc chi phí khi chờ và ba điều kiện chi phí trước khi mở. Kiểm tra hành động, căn cứ, định danh và trạng thái phiên khi biết, cùng các trường bàn giao áp dụng.

- [X] T025 [P] [US2] Đọc khoảng byte do gate xác định, kiểm tra bằng chứng và so sánh với lịch sử hợp lệ trong `src/wsx/diagnostics.py`. Lưu dấu vết và tạo chẩn đoán dẫn về nhật ký gốc để chuyển cho lần thử mới. Áp dụng [data-model.md](data-model.md#bản-ghi) cho `Đoạn lỗi và so sánh.Định danh gate/bước/lượt`, `Đoạn lỗi và so sánh.lần thử nguồn`, `Đoạn lỗi và so sánh.hash đoạn`, `Đoạn lỗi và so sánh.mốc byte đầu/cuối`, `Đoạn lỗi và so sánh.tham chiếu bản ghi bất biến` và `Đoạn lỗi và so sánh.tham chiếu đoạn đối chiếu và kết luận`. FR-006.
- [X] T026 [P] [US2] Đánh giá phiên im lặng từ mốc tiến độ, trạng thái và mức tiêu thụ trong `src/wsx/liveness.py`. Trả căn cứ để tiếp tục theo dõi, yêu cầu dừng hoặc bàn giao. Kiểm tra phản hồi dừng đúng job, tiến trình và tác động còn chờ theo hợp đồng. FR-001, FR-003, FR-008.
- [X] T027 [US2] Ghi giữ chỗ và xác nhận lượt thử lại trong `src/wsx/state.py` cùng checkpoint và biên nhận mở phiên. Kiểm tra số lần thử lại khi chuẩn bị mở, xác nhận số đã dùng khi phiên mở, giải phóng giữ chỗ khi xác minh chưa mở, và cho phép chờ/gate cho lần thử lại cuối. Áp dụng `Lượt chạy.số phiên thử lại đã xác nhận`, `Lần thử và ý định.biên nhận bắt đầu hoặc vắng mặt` và `Lần thử và ý định.số thứ tự tại bước` trong [data-model.md](data-model.md#bản-ghi). FR-001, FR-006, FR-007.
- [X] T028 [US2] Kết nối so lỗi, đánh giá phiên treo và giữ chỗ thử lại trong `src/wsx/runner.py`. Sau khi xác nhận dừng an toàn, gọi gate với loại `attempt_output` cho đúng lần thử. Thiếu đầu ra đã xác minh ghi `fail` và áp dụng điều kiện thử lại. Tình trạng đầu ra chưa rõ ghi `unverified` và bàn giao kèm bằng chứng thiếu. Khi chưa xác nhận dừng, bàn giao kèm định danh và trạng thái quan sát được. Phiên thử lại đủ điều kiện nhận chẩn đoán dẫn về nguồn. Lưu phản hồi yêu cầu dừng và bằng chứng đến muộn qua `src/wsx/handoff.py`. FR-001, FR-003, FR-006, FR-007, FR-008, FR-013.
- [X] T029 [US2] Kiểm thử đủ 13 ca SC-002 theo `specs/003-wsx-sequential-runner/quickstart.md` trong `tests/integration/test_limits_and_retry.py`. Đối chiếu kết luận gate, bằng chứng và số phiên thử lại ở hai ca phiên treo đã dừng an toàn. Kiểm tra ngân sách khi chờ phiên, gate và duyệt, cùng 0 phiên được mở ở ca thiếu năng lực chi phí.

## Giai đoạn 5 — US3 Tiếp tục một lượt bị gián đoạn (P1)

**Mục tiêu** — Khôi phục cùng mã lượt và mức dùng, giữ đúng lần thử, ngăn mở trùng và cho phép người phụ trách bổ sung bằng chứng để tiếp tục bàn giao đủ điều kiện.

**Nghiệm thu độc lập** — Gián đoạn fixture trước và sau lời gọi mở phiên hoặc gate. Kiểm tra tái sử dụng gate, theo dõi đúng job còn chạy, kiểm tra lại an toàn hoặc bàn giao. Đối chiếu hai yêu cầu đồng thời, thời gian điều phối đã dùng, chi phí trong gián đoạn và ba ca tiếp tục sau bàn giao của SC-003.

- [X] T030 [P] [US3] Đối chiếu biên nhận sử dụng trong `src/wsx/limits.py`. Khử trùng lặp khoản đã ghi, xác minh biên khoảng hoạt động, loại thời gian gián đoạn, cộng chi phí phát sinh của job còn chạy và báo phần chưa xác minh. Áp dụng `Mức tiêu thụ.Khoảng hoạt động segment_id`, `Mức tiêu thụ.số nanô giây đã cộng`, `Mức tiêu thụ.mã biên nhận/mốc đơn điệu của sổ chi phí` và `Mức tiêu thụ.tổng theo lần thử` trong [data-model.md](data-model.md#bản-ghi). FR-001, FR-007.
- [X] T031 [P] [US3] Triển khai yêu cầu ký `resume-evidence` trong `src/wsx/reviews.py` dựa trên hộp yêu cầu hiện có, gắn đúng người phụ trách, đích bàn giao và hash tài liệu bổ sung, đồng thời ghi nhận phát lại idempotent. Áp dụng `Bàn giao.handoff_id` và `Bàn giao.yêu cầu bổ sung` trong [data-model.md](data-model.md#bản-ghi). FR-007, FR-008.
- [X] T032 [US3] Xây đối chiếu trong `src/wsx/recovery.py` để kiểm tra checkpoint, mức dùng, biên nhận phiên/gate và snapshot theo mã thao tác. Chọn dùng gate đã lưu, nối đúng job, tiếp tục ý định mở khi xác nhận chưa từng mở, chạy lại gate khi lần trước đã kết thúc hoặc dừng an toàn và gate cho phép, hoặc bàn giao. Với gate `review_revision`, đối chiếu đúng ứng viên và áp dụng kết luận qua luồng duyệt để việc khôi phục không mở phiên AI hoặc tạo đích duyệt trùng. Ghi căn cứ trước tác động kế tiếp. FR-001, FR-003, FR-004, FR-007, FR-008, FR-012.
- [X] T033 [US3] Nối khôi phục và mở lại bàn giao trong `src/wsx/runner.py`. Giữ khóa qua đối chiếu và thao tác, xác minh bằng chứng bổ sung và giới hạn trước khi tiếp tục. Giữ nguyên mã lượt, lịch sử và mức dùng. Khi còn thiếu căn cứ, giữ trạng thái bàn giao. FR-001, FR-007, FR-008.
- [X] T034 [US3] Thêm `resume --run ID` và nối `resume-evidence` với `request`/`submit` trong `src/wsx/cli.py`. Trả trạng thái lưu và mã `5` nếu khóa bận, mã `4` nếu lượt còn bàn giao và kết quả theo hợp đồng khi có thể tiếp tục. FR-007, FR-008.
- [X] T035 [US3] Mở rộng `tests/fixtures/wsx_demo.py` với điểm ngắt trước và sau lời gọi phiên/gate, biên nhận và chi phí đến trong lúc runner vắng mặt, cùng bằng chứng để tái hiện cả lần tiếp tục đồng thời và bàn giao thiếu căn cứ. SC-003.
- [X] T036 [US3] Kiểm thử bốn kết quả đối chiếu, cả hai biên tác động ngoài, việc chỉ một tiến trình giữ quyền điều phối, bộ đếm qua gián đoạn và ba trường hợp mở lại bàn giao trong `tests/integration/test_recovery.py`. Kiểm tra cùng mã lượt, mức dùng, định danh lần thử và số job khi tiếp tục. SC-003.

## Giai đoạn 6 — Hoàn thiện và nghiệm thu chung

**Mục đích** — Kiểm chứng hồ sơ thực thi Linux và toàn bộ ma trận nghiệm thu.

- [X] T037 [P] Tích hợp bộ giám sát Codex cho Linux trong `src/wsx/codex_supervisor.py` theo giao diện T007. Dùng `codex exec --json` cho từng bước với quyền theo hồ sơ và cấu hình chặn yêu cầu nâng quyền. Giữ bền vững ánh xạ mã thao tác đến tối đa một job, tiến độ và bằng chứng dừng qua gián đoạn. Ràng buộc `start` vào vùng đã được `prepare` xác minh và chỉ công bố năng lực chi phí có bằng chứng đáp ứng hợp đồng. FR-001, FR-003, FR-007, FR-011.
- [X] T038 [P] Cài hồ sơ Linux và worker gate trong `src/wsx/linux_profile.py` theo giao diện T007. Dùng mount namespace để cấp bản đã duyệt chỉ đọc tại đường dẫn Spec Kit, che bản làm việc và hợp đồng ngoài manifest, cấp đầu ra ghi riêng và xác minh biên nhận. Áp dụng Landlock ABI 3 trở lên trước khi mở agent để cho phép tạo và sửa tại chỗ trong vùng được giao, đồng thời chặn xóa tệp có sẵn hoặc thay thế bằng đổi tên ngay khi thao tác. Tách quyền agent và worker, bảo vệ gate, kết luận, trạng thái, khóa, cấu hình, metadata Git và thông tin xác thực ngoài worktree. FR-004, FR-005, FR-009, FR-011.
- [X] T039 Nối chính sách chuẩn bị và cách ly T038 với bộ giám sát T037 trong `src/wsx/codex_supervisor.py` và đăng ký hồ sơ qua `src/wsx/config.py` và `src/wsx/cli.py`. Xác minh năng lực cách ly, theo dõi job và chi phí trước khi mở phiên, đồng thời yêu cầu quyết định thử nghiệm trước khi bật hồ sơ thực tế theo `specs/002-wsx-architecture-baseline/architecture.md`. FR-001, FR-003, FR-004, FR-005, FR-011.
- [ ] T040 Kiểm chứng với agent quyền thấp và worker chạy kiểm tra thật trong `tests/integration/test_linux_isolation.py`. Xác nhận agent tạo được tệp mới, sửa được tệp có sẵn tại chỗ, và tệp còn nguyên sau khi hệ điều hành từ chối xóa hoặc thay thế bằng đổi tên. Xác nhận worker ghi được đầu ra riêng, snapshot chỉ đọc và hệ điều hành chặn ghi vào gate, kết luận, khóa và cấu hình. SC-004.
- [ ] T041 Chạy ma trận SC-001 đến SC-009 từ `tests/integration/` và CLI fixture theo `specs/003-wsx-sequential-runner/quickstart.md` trên Windows và Linux, gồm ca cách ly riêng trên Linux. Đối chiếu mã thoát, số phiên, thứ tự bước, phiên bản đã duyệt và tham chiếu bằng chứng với tiêu chí nghiệm thu.

## Tiền đề và thứ tự thực hiện

```text
Thiết lập → Nền tảng → US1 → US2 → US3 → Hoàn thiện và nghiệm thu chung
```

- Nền tảng bắt đầu sau T002. T003–T007 có thể chạy cùng đợt. T008–T010 dùng hợp đồng và lưu trữ đã hoàn thành ở đợt trước.
- US1 hoàn thành nền tảng trước T011. T011–T013 dùng các giao diện đã xác lập. T014–T017 cần hợp đồng chạy gate và snapshot dùng chung. T018–T021 nối các thành phần qua CLI và fixture. T022–T024 bắt đầu sau T021.
- US2 dùng vòng lặp, kho bằng chứng và fixture US1. T025–T026 có thể chạy đồng thời. T028 tích hợp sau T025–T027 và T029 nghiệm thu sau T028.
- US3 dựa trên lưu trữ US1 và quy tắc dừng US2. T030–T031 có thể chạy đồng thời. T032–T034 lần lượt đối chiếu, áp dụng dưới khóa và nối CLI. T035 chuẩn bị fixture cho T036 sau khi giao diện khôi phục đã có.
- Giai đoạn cuối bắt đầu khi ba kịch bản đạt. T037–T038 triển khai hai thành phần độc lập trước khi nối hồ sơ ở T039. T041 dùng kết quả cách ly T040.

Các tiền đề trực tiếp theo mã công việc, bao gồm các mốc chuyển giai đoạn.

```json
{
  "T001": [], "T002": ["T001"],
  "T003": ["T002"], "T004": ["T002"], "T005": ["T002"], "T006": ["T002"], "T007": ["T002"],
  "T008": ["T004", "T005", "T007"], "T009": ["T003", "T008"], "T010": ["T006", "T009"],
  "T011": ["T010"], "T012": ["T010"], "T013": ["T010"], "T014": ["T011", "T012"],
  "T015": ["T014"], "T016": ["T014"], "T017": ["T014"],
  "T018": ["T015", "T016", "T017"], "T019": ["T013", "T018"], "T020": ["T019"], "T021": ["T020"],
  "T022": ["T021"], "T023": ["T021"], "T024": ["T021"],
  "T025": ["T022", "T023", "T024"], "T026": ["T022", "T023", "T024"], "T027": ["T025", "T026"],
  "T028": ["T027"], "T029": ["T028"],
  "T030": ["T029"], "T031": ["T029"], "T032": ["T030", "T031"],
  "T033": ["T032"], "T034": ["T033"], "T035": ["T034"], "T036": ["T035"],
  "T037": ["T036"], "T038": ["T036"], "T039": ["T037", "T038"], "T040": ["T039"], "T041": ["T040"]
}
```

## Ví dụ thực hiện song song

- **US1** — Sau nền tảng, triển khai adapter T011, kho snapshot T012 và hộp yêu cầu ký T013 cùng đợt. Sau khi fixture hoạt động, viết ba bộ kiểm thử T022–T024 cùng đợt.
- **US2** — Sau US1, xây so sánh lỗi T025 và đánh giá phiên treo T026 song song. Nối cả hai vào vòng lặp ở T028 sau khi giữ chỗ thử lại đã được triển khai.
- **US3** — Sau US2, triển khai đối chiếu mức dùng T030 và yêu cầu ký bổ sung bằng chứng T031 song song. Đưa cả hai vào luồng khôi phục ở T032–T034.

## Chiến lược triển khai

1. Hoàn thành T001–T024 để trình diễn MVP bằng fixture. Điểm dừng nghiệm thu là một lượt CLI tuần tự có bốn gate truy vết được và hai quyết định duyệt đúng phiên bản.
2. Bổ sung và nghiệm thu US2 cho lỗi, thử lại và bàn giao. Tiếp theo, nghiệm thu riêng US3 cho đối chiếu qua gián đoạn và tiếp tục cùng lượt.
3. Kiểm chứng hồ sơ Linux và chạy ma trận đa nền tảng. Chỉ chạy tác vụ thực tế sau khi người phụ trách quyết định theo điều kiện thử nghiệm 002 và hồ sơ đã có bằng chứng về quyền, theo dõi job và chi phí.

## Phase 7: Convergence

- [ ] T042 [CRITICAL] Bổ sung biên nhận bền vững để chốt khoảng hoạt động đã xác minh khi runner Linux bị gián đoạn trong `src/wsx/codex_supervisor.py`, `src/wsx/runner.py`, `src/wsx/recovery.py` và `src/wsx/limits.py`. Khi khôi phục, dùng số đã xác minh, loại thời gian runner vắng mặt khỏi hạn điều phối, đối chiếu chi phí phát sinh và nối đúng job nếu đủ điều kiện. Kiểm thử với bộ giám sát Linux và lưu căn cứ bàn giao khi thiếu bằng chứng. Theo Hiến chương III, FR-001, FR-007, SC-003 và T037 (contradicts).
- [ ] T043 [CRITICAL] Ràng buộc việc xuất bản và thu tệp với vùng làm việc cùng bằng chứng của đúng lần thử trong `src/wsx/linux_profile.py`, `src/wsx/codex_supervisor.py` và `src/wsx/runner.py`. Kiểm thử tệp đã tồn tại, tệp còn lại từ lần thử trước và phiên dừng an toàn với đầu ra thiếu hoặc chưa xác minh. Xác minh gate chỉ đạt khi đầu ra có nguồn hợp lệ. Theo FR-003, FR-009, FR-013, US1/AC1, US2/AC4 và T012 (contradicts).
- [ ] T044 Đối chiếu các tiền đề thực tế của danh sách công việc với bản kế hoạch đã duyệt trong `src/wsx/gates/tasks.py`. Bổ sung ca đồ thị hợp lệ về cú pháp nhưng bỏ sót một tiền đề bắt buộc trong `tests/integration/test_gates.py` và xác nhận gate giữ bước hoặc bàn giao. Theo FR-009, SC-006 và T016 (partial).
- [ ] T045 Gắn thuộc tính thực thi của tệp trong bản thay đổi vào bằng chứng snapshot triển khai và bảo toàn thuộc tính đó khi dựng cây chỉ đọc cho worker trong `src/wsx/snapshots.py`, `src/wsx/gates/implementation.py` và `src/wsx/linux_profile.py`. Kiểm thử tệp thực thi mới và đối chiếu kết quả worker với đúng snapshot. Theo FR-009 và T017 (partial).
- [ ] T046 Chuyển định danh lượt, bước, lần thử, phạm vi ghi và vị trí ghi kết quả được cấp trong vùng cách ly vào lời giao việc cho Codex trong `src/wsx/codex_supervisor.py` và `src/wsx/linux_profile.py`. Kiểm thử lời giao cho đúng một bước, gồm lần thử lại có chẩn đoán. Theo FR-003, T018 và T037 (partial).
- [ ] T047 Hoàn tất phần nghiệm thu Linux của T040–T041. Chạy `tests/integration/test_linux_isolation.py`, ma trận SC-001–SC-009 và lượt CLI fixture theo `specs/003-wsx-sequential-runner/quickstart.md` trên Linux phù hợp. Lưu kết quả agent và worker dưới quyền hệ điều hành, thứ tự bước, mã thoát và các tham chiếu bằng chứng. Theo SC-004, T040 và T041 (partial).
