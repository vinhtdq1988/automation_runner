---
description: "Danh sách công việc triển khai tính năng 005"
---

# Công việc triển khai 005 – Điều hướng và tiến trình workflow trong extension wsx

**Đầu vào** [Đặc tả](spec.md), [kế hoạch](plan.md), [nghiên cứu](research.md), [mô hình dữ liệu](data-model.md), [hợp đồng CLI và bảng wsx](contracts/workflow-navigation.md) và [hướng dẫn nghiệm thu](quickstart.md).

**Phạm vi mỗi đầu việc** Đường dẫn in đậm trong checklist là tệp duy nhất được sửa hoặc kiểm tra trực tiếp. Các trích dẫn `data-model.md` chỉ dùng để tra cứu ràng buộc. Mọi đường dẫn tính từ gốc repo. `[P]` đánh dấu các việc có thể thực hiện đồng thời tại đầu giai đoạn tương ứng. Các ca kiểm thử tự động trong hướng dẫn nghiệm thu được bổ sung sau phần triển khai của câu chuyện.

## Giai đoạn 1 – Chuẩn bị

**Mục tiêu** Có fixture dùng được worktree riêng theo lượt, quan sát được phiên AI đang hoạt động và biết điểm kiểm tra ban đầu của extension.

- [X] T001 [P] Thêm `--session-seconds` và giữ thời lượng mặc định. Cho fixture nhận cấu hình hiệu lực của lượt do runner cấp sau khi xác minh worktree đúng repo mẫu, commit cơ sở và đường dẫn cấp đã lưu. Dùng worktree của lượt cho đầu ra và helper sửa bản duyệt, giữ đường chạy fixture với worktree cố định trong **`tests/fixtures/wsx_demo.py`**.
- [X] T002 [P] Kiểm tra các phiên bản nền tảng và lệnh `check`, `test`, `test:host`, `package` đã khai báo trong **`extensions/vscode-wsx/package.json`**.

## Giai đoạn 2 – Nền tảng dùng chung

**Mục tiêu** Lưu bền vững ý định khởi chạy và slot phiên AI, xác minh quyền cấp worktree và giữ khả năng đọc dữ liệu 003/004.

- [X] T003 [P] Bổ sung migration SQLite giao dịch có phiên bản và điều kiện chuyển đổi khi writer cũ đã dừng, phiên cũ đã kết thúc hoặc được đối chiếu. Lưu cấu hình kho và tín hiệu điều phối theo `data-model.md` (`Kho trạng thái.state-dir`, `Kho trạng thái.phiên bản schema`, `Kho trạng thái.max_sessions`, `Kho trạng thái.thư mục cha worktree tin cậy`, `Kho trạng thái.dispatcher_heartbeat_at`) trong **`src/wsx/state.py`**.
- [X] T004 [P] Kiểm tra thư mục cha do runner quản lý và dẫn xuất cấu hình hiệu lực từ cấu hình nguồn, với hash riêng. Đối chiếu `data-model.md` (`Kho trạng thái.thư mục cha worktree tin cậy`, `Cấp worktree.repo và Git common-dir đã xác minh`, `Cấp worktree.commit cơ sở`, `Cấp worktree.cấu hình hiệu lực và hash`) trong **`src/wsx/config.py`**.
- [X] T005 [P] Bổ sung khóa điều phối theo kho và khóa độc quyền theo đường dẫn worktree chuẩn hóa, dùng cơ chế khóa hiện có trên Windows và Linux, trong **`src/wsx/run_lock.py`**.
- [X] T006 Thêm xác minh pilot v2 theo namespace, vị trí tệp và bộ trường đã ký trong hợp đồng. Giữ luồng pilot v1 cho worktree cố định trong **`src/wsx/cli.py`**.
- [X] T007 Lưu mã lượt, thứ tự tiếp nhận, yêu cầu có thể phát lại và ý định cấp worktree trong cùng giao dịch. Đối chiếu `data-model.md` (`Lượt chạy.run_id`, `Lượt chạy.mode`, `Lượt chạy.display_name`, `Lượt chạy.created_at`, `Lượt chạy.workflow đã xác minh`, `Lượt chạy.checkpoint`, `Yêu cầu chạy.request_id`, `Yêu cầu chạy.run_id`, `Yêu cầu chạy.thứ tự nhận bền vững`, `Yêu cầu chạy.cấu hình tác vụ nguồn chuẩn hóa`, `Yêu cầu chạy.dấu vết phê duyệt`, `Yêu cầu chạy.trạng thái và lý do chờ`, `Cấp worktree.run_id`, `Cấp worktree.đường dẫn dự kiến`, `Cấp worktree.trạng thái cấp`) trong **`src/wsx/state.py`**.
- [X] T008 Giữ slot nguyên tử cùng `reserve_session`, lưu lý do khi hết chỗ và tuần tự hóa hạ trần với cấp slot bằng giao dịch ghi. Áp dụng quy tắc từ chối hạ trần trong `data-model.md` (`Kho trạng thái.max_sessions`) và đối chiếu `data-model.md` (`Slot phiên AI.operation_id`, `Slot phiên AI.run_id`, `Slot phiên AI.step_id`, `Slot phiên AI.attempt_id`, `Slot phiên AI.mốc giữ hoặc trả chỗ`) trong **`src/wsx/state.py`**.
- [X] T009 Áp dụng điều kiện trả slot dựa trên biên nhận đã xác minh hoặc kết luận dứt khoát về ý định chưa mở. Đối chiếu `data-model.md` (`Slot phiên AI.mốc giữ hoặc trả chỗ`) trong **`src/wsx/state.py`**.
- [X] T010 Tăng phiên bản quan sát trong cùng giao dịch ghi checkpoint, biên nhận và vòng đời hàng chờ theo `data-model.md` (`Lượt chạy.observation_revision`). Giữ khóa ghi `checkpoint.sequence` riêng trong **`src/wsx/state.py`**.
- [X] T011 Tăng phiên bản quan sát ngay trong giao dịch nhận quyết định đã xác minh. Áp dụng `data-model.md` (`Lượt chạy.observation_revision`, `Quyết định.request_id`, `Quyết định.target_id`, `Quyết định.version_digest`, `Quyết định.hành động`, `Quyết định.kết quả tiếp nhận hoặc áp dụng`) trong **`src/wsx/reviews.py`**.
- [X] T012 Đối chiếu slot và ý định mở phiên với supervisor khi phục hồi. Giữ slot khi kết quả còn bất định và dùng quy tắc trả slot của `data-model.md` (`Slot phiên AI.mốc giữ hoặc trả chỗ`) trong **`src/wsx/recovery.py`**.

**Điểm kiểm tra** Kho cũ đọc được sau migration. Kho đã bật điều phối có thể xác định lượt chờ, slot và ý định còn phải đối chiếu sau khi khởi động lại.

## Giai đoạn 3 – US1. Biết cần làm gì khi mở bảng wsx (P1, MVP)

**Mục tiêu** Bảng đưa người vận hành tới hành động phù hợp. Lượt được tiếp nhận mở ngay theo mã và tự chạy khi đủ điều kiện.

**Kiểm tra độc lập** Mở bảng ở chế độ hạn chế, thiếu thiết lập, điều phối chưa sẵn sàng, sẵn sàng, đang chờ slot, chờ duyệt, có thể tiếp tục và bàn giao. Dùng thông tin cấp lượt để tới bước hiện hành, bản duyệt hoặc chi tiết bàn giao. Với trần 1, gửi lượt thứ hai, đóng hai cửa sổ và xác nhận cùng mã tự mở đúng một phiên khi có chỗ. Áp dụng SC-001 và SC-005.

- [X] T013 [P] [US1] Cho phép chọn fixture mẫu đã chuẩn bị, xác minh kết nối theo host và dùng chung thư mục trạng thái giữa hai cửa sổ trong **`extensions/vscode-wsx/src/setup.ts`**.
- [X] T014 [P] [US1] Tạo bộ giải mã phản hồi `enqueue`, `scheduler-status` và phần cấp lượt của `progress` phiên bản 1. Nhận diện năng lực CLI cũ qua kiểm tra lệnh và giữ lỗi đọc của CLI có hỗ trợ tiến trình trong **`extensions/vscode-wsx/src/protocol.ts`**.
- [X] T015 [US1] Chuẩn hóa tên hiển thị và phần tên của mã theo hợp đồng. Dùng giao dịch tiếp nhận để cấp mã ổn định kể cả khi gửi đồng thời hoặc phát lại yêu cầu. Áp dụng `data-model.md` (`Lượt chạy.run_id`, `Lượt chạy.display_name`, `Yêu cầu chạy.request_id`) trong **`src/wsx/scheduler.py`**.
- [X] T016 [US1] Cấp hoặc đối chiếu worktree đã ghi ý định từ vị trí tin cậy bằng Git, vô hiệu hóa hook khi cấp, kiểm tra quyền, commit và phạm vi tệp. Giữ trạng thái dở dang để bàn giao. Áp dụng `data-model.md` (`Cấp worktree.repo và Git common-dir đã xác minh`, `Cấp worktree.commit cơ sở`, `Cấp worktree.đường dẫn dự kiến`, `Cấp worktree.trạng thái cấp`, `Cấp worktree.cấu hình hiệu lực và hash`) trong **`src/wsx/scheduler.py`**.
- [X] T017 [US1] Điều phối công việc đủ điều kiện theo thứ tự tiếp nhận và giám sát worker theo lượt dưới khóa cấp kho. Sau khởi động lại, đối chiếu worker, worktree và slot để phục hồi cùng lượt tại bước chờ đã lưu trước khi mở phiên mới. Phát và xóa tín hiệu theo `data-model.md` (`Kho trạng thái.dispatcher_heartbeat_at`) trong **`src/wsx/scheduler.py`**.
- [X] T018 [US1] Cho runner kích hoạt lượt đã tiếp nhận bằng cấu hình hiệu lực và workflow lưu theo lượt. Xác minh lại quyền trước khi mở hoặc phục hồi phiên, dùng khóa worktree cho cả lượt cấp tự động và lượt worktree cố định trong **`src/wsx/runner.py`**.
- [X] T019 [US1] Xử lý hết slot tại bước hiện hành cho mọi đường mở phiên, gồm bắt đầu, tiếp tục và thử lại. Worker đã kích hoạt giữ khóa lượt, kiểm tra lại slot theo nhịp có giới hạn và áp dụng sổ thời gian cùng điều kiện mở phiên. Giữ số lần thử và chi phí trong thời gian chờ, chỉ ghi ý định cùng giao dịch cấp được slot trong **`src/wsx/runner.py`**.
- [X] T020 [US1] Tạo bản đọc `progress` phiên bản 1 trong một snapshot SQLite, gồm định danh, phiên bản, trạng thái lượt, lý do chờ, bước hiện hành, đích duyệt, bàn giao và thao tác runner cho phép. US2 bổ sung `stages`. Chỉ báo quyết định chờ áp dụng khi còn khớp đích theo `data-model.md` (`Bản duyệt.target_id`, `Bản duyệt.version_digest`, `Bản duyệt.hành động được phép`, `Quyết định.kết quả tiếp nhận hoặc áp dụng`) trong **`src/wsx/progress.py`**.
- [X] T021 [US1] Kết nối `configure-scheduler`, `scheduler-status` và `dispatch` theo hợp đồng, gồm lỗi hạ trần, độ mới tín hiệu và đường chuyển cấu hình hiệu lực của worktree riêng cho factory fixture đã đăng ký, trong **`src/wsx/cli.py`**.
- [X] T022 [US1] Kết nối `enqueue` với giao dịch tiếp nhận và trả JSON, mã thoát theo hợp đồng trong **`src/wsx/cli.py`**.
- [X] T023 [US1] Cho `resume` tìm cấu hình hiệu lực và kiểm tra quyền của lượt do điều phối quản lý. Giữ JSON và mã thoát cũ trong **`src/wsx/cli.py`**.
- [X] T024 [US1] Xuất bản đọc cấp lượt qua `progress --run`, chuyển tiếp nguyên cấu trúc bản đọc khi US2 mở rộng. Đối chiếu cặp đích và phiên bản khi `request` xuất yêu cầu duyệt, yêu cầu tải lại nếu đích đổi, trong **`src/wsx/cli.py`**.
- [X] T025 [US1] Lưu mã yêu cầu khởi chạy khi chờ xác nhận và sử dụng lại nếu mất phản hồi. Chọn đúng mã runner trả về, cho mở mã có sẵn theo kho, trong **`extensions/vscode-wsx/src/runs.ts`**.
- [X] T026 [US1] Làm mới dữ liệu cấp lượt khi đổi lựa chọn hoặc theo yêu cầu, sau đó đọc mỗi 2 giây khi bảng mở với thời hạn 2 giây. Dùng `status` khi CLI thiếu `progress`. Theo dõi phiên bản và giờ đọc thành công, đánh dấu dữ liệu cũ và khóa thao tác cần đích đến khi xác minh lại. Đọc `scheduler-status` độc lập cùng nhịp và khi thiết lập hoặc đổi kho. Bỏ phản hồi sai ngữ cảnh hoặc đã bị thay thế trong **`extensions/vscode-wsx/src/runs.ts`**.
- [X] T027 [US1] Ràng buộc xuất yêu cầu và nộp chữ ký với lượt, đích và hash đã xem. Xác minh đích hiện hành trước khi nộp và đưa hướng dẫn tương ứng khi CLI cũ hoặc đích đổi trong **`extensions/vscode-wsx/src/reviews.ts`**.
- [X] T028 [US1] Nối hành động cấp quyền, thiết lập, kiểm tra lại, chạy hoặc mở lượt theo workspace và kết nối. Khi kho đã cấu hình và điều phối chưa sẵn sàng, vẫn cho lưu yêu cầu và hướng dẫn khôi phục trên host trong **`extensions/vscode-wsx/src/extension.ts`**.
- [X] T029 [US1] Dùng dữ kiện cấp lượt để nối hành động tới lý do chờ, thông tin bước hiện hành, bản duyệt, tiếp tục, bằng chứng hoặc kết quả. Cho mở bản duyệt và chi tiết bàn giao trong tối đa hai thao tác từ lượt đã chọn trong **`extensions/vscode-wsx/src/extension.ts`**.
- [X] T030 [US1] Kiểm thử hợp đồng tiếp nhận và phát lại với đầu vào giống hoặc khác trong **`tests/integration/test_scheduler.py`**.
- [X] T031 [US1] Kiểm thử tự chạy với trần 1, trần chung cho `start` và `resume`, hạ trần cạnh tranh với cấp slot và chờ slot trước lần thử lại. Đối chiếu lỗi hạ trần, cấu hình có hiệu lực, vị trí bước và số phiên thử thực sự đã mở trong **`tests/integration/test_scheduler.py`**.
- [X] T032 [US1] Kiểm thử khởi động lại điều phối trước và sau cấp worktree, sau khi giữ slot, sau khi mở phiên trước biên nhận và khi worker đang chờ slot ở bước thử lại. Kiểm tra tín hiệu điều phối hết hạn khi tiến trình dừng bất ngờ trong **`tests/integration/test_scheduler.py`**.
- [X] T033 [US1] Kiểm thử trên VS Code host việc mở đúng lượt đã lưu khi điều phối chưa sẵn sàng, giữ mã khi tín hiệu phục hồi, chặn thao tác khi thiếu quyền hoặc thiếu thiết lập và điều hướng tới đích duyệt hoặc bàn giao trong **`extensions/vscode-wsx/tests/host-suite.cjs`**.

## Giai đoạn 4 – US2. Đọc tiến độ của cả lượt (P1)

**Mục tiêu** Thấy sáu bước theo ba giai đoạn, bước hiện hành và trạng thái có căn cứ, kể cả khi kết nối gián đoạn.

**Kiểm tra độc lập** Dùng lượt mẫu ở các mốc đang chạy, kiểm tra gate, chờ duyệt và đã nộp chữ ký. So thứ tự và trạng thái với runner, đo cập nhật tối đa 5 giây. Mô phỏng lỗi đọc, đổi lượt và trả phản hồi muộn, gồm cùng mã ở hai kho. Áp dụng SC-002.

- [X] T034 [P] [US2] Khai báo ánh xạ bước Spec Kit vào ba giai đoạn theo `data-model.md` (`Bước.step_id`, `Bước.thứ tự`, `Bước.vai trò`, `Bước.giai đoạn`) trong **`src/wsx/adapters/speckit.py`**.
- [X] T035 [P] [US2] Mở rộng bộ giải mã để đọc và kiểm tra `stages` cùng mã trạng thái bước theo hợp đồng `progress` trong **`extensions/vscode-wsx/src/protocol.ts`**.
- [X] T036 [US2] Bổ sung `stages` theo thứ tự workflow và chiếu trạng thái từng bước từ biên nhận, gate, inbox và chuyển bước đã lưu. Giữ kết quả cũ khi từ chối hoặc bàn giao, dùng **Chưa xác định** khi thiếu căn cứ, theo `data-model.md` (`Bước.trạng thái`, `Bước.các tham chiếu lịch sử`) trong **`src/wsx/progress.py`**.
- [X] T037 [US2] Đưa `stages` vào cùng cơ chế làm mới và kiểm tra phiên bản của T026. Giữ dữ liệu bước đã xác nhận khi lỗi đọc và dùng dữ liệu của `status` cho CLI cũ theo khả năng xác minh trạng thái trong **`extensions/vscode-wsx/src/runs.ts`**.
- [X] T038 [US2] Hiển thị cây lượt, giai đoạn và bước theo thứ tự, nhãn chữ tiếng Việt, dấu bước hiện hành, mốc xác nhận cuối và trạng thái tiếp nhận chữ ký trong **`extensions/vscode-wsx/src/extension.ts`**.
- [X] T039 [US2] Kiểm thử hợp đồng `progress` ở các mốc phiên vừa kết thúc, gate đang chạy, đã nhận chữ ký, đã áp dụng quyết định và dữ liệu cũ thiếu lịch sử, trong **`tests/integration/test_progress.py`**.
- [X] T040 [US2] Kiểm thử VS Code host khi mất kết nối, giữ bản đọc và mốc xác nhận cuối, đánh dấu dữ liệu cũ và khóa thao tác cần đích hiện hành trong **`extensions/vscode-wsx/tests/host-suite.cjs`**.
- [X] T041 [US2] Kiểm thử VS Code host khi phản hồi phiên bản cũ, lượt cũ hoặc cùng mã ở kho khác đến muộn. Xác nhận dữ liệu và đích thao tác giữ đúng ngữ cảnh trong **`extensions/vscode-wsx/tests/host-suite.cjs`**.

## Giai đoạn 5 – US3. Theo dõi vòng thử lại và vòng sửa bản duyệt (P1)

**Mục tiêu** Gắn đúng lần thử, gate, bản duyệt và quyết định vào bước tương ứng, với đường dẫn xem bản lịch sử theo dữ kiện đã lưu.

**Kiểm tra độc lập** Mở các lượt có thử lại AI, kiểm tra lại gate, sửa đạt, sửa trượt và bàn giao thiếu bằng chứng. Đếm lần thử theo phiên thực sự đã mở, đối chiếu đích hiện hành và thử xem bản cũ cũng như nộp chữ ký cũ. Áp dụng SC-003.

- [X] T042 [P] [US3] Tìm phiên bản lịch sử theo sự kiện duyệt của đúng lượt và đối chiếu snapshot, hash, giới hạn đọc và phạm vi đường dẫn như 004. Áp dụng `data-model.md` (`Bản duyệt.target_id`, `Bản duyệt.version_digest`, `Bản duyệt.review_step_id`, `Bản duyệt.snapshot đã lưu`) trong **`src/wsx/snapshots.py`**.
- [X] T043 [P] [US3] Bổ sung kiểu dữ liệu và bộ giải mã lịch sử cho lần thử, lần kiểm tra, bản duyệt, hiệu lực và quyết định theo hợp đồng trong **`extensions/vscode-wsx/src/protocol.ts`**.
- [X] T044 [US3] Chiếu lần thử theo biên nhận đã mở phiên và gắn lần kiểm tra tương ứng. Giữ số lần thử khi theo dõi lại hoặc chạy lại gate. Áp dụng `data-model.md` (`Lần thử AI.attempt_id`, `Lần thử AI.step_id`, `Lần thử AI.thứ tự phiên đã mở`, `Lần thử AI.kết quả và lý do thử lại nếu có`, `Lần kiểm tra.gate_execution_id`, `Lần kiểm tra.attempt_id`, `Lần kiểm tra.source_step_id`, `Lần kiểm tra.loại đầu vào`, `Lần kiểm tra.kết luận và bằng chứng`, `Lần kiểm tra.review_step_id`) trong **`src/wsx/progress.py`**.
- [X] T045 [US3] Chiếu phiên bản duyệt và quyết định theo bước duyệt, nối gate sửa đổi với bước AI nguồn và xác định hiệu lực từ sự kiện đã lưu. Áp dụng `data-model.md` (`Bản duyệt.gate và quyết định của bản`, `Bản duyệt.hành động được phép`, `Quyết định.kết quả tiếp nhận hoặc áp dụng`) trong **`src/wsx/progress.py`**.
- [X] T046 [US3] Nối tùy chọn `review-snapshot --historical` với bản đọc lịch sử. Giữ hành vi xác minh đích đang hiệu lực cho lệnh mặc định trong **`src/wsx/cli.py`**.
- [X] T047 [US3] Mở snapshot lịch sử ở chế độ chỉ xem và hiển thị tình trạng hiệu lực của bản. Chỉ cấp thao tác ký khi quan sát đã xác minh đích hiện hành trong **`extensions/vscode-wsx/src/reviews.ts`**.
- [X] T048 [US3] Thêm cây lịch sử dưới bước, gồm số lần thử, lý do thử lại, kết luận kiểm tra, bản sửa và hiệu lực. Hiển thị bước AI nguồn trong vòng sửa và hướng xử lý khi bàn giao trong **`extensions/vscode-wsx/src/extension.ts`**.
- [X] T049 [US3] Kiểm thử lịch sử thử lại AI và kiểm tra lại gate, đối chiếu số thử với biên nhận phiên đã mở trong **`tests/integration/test_progress.py`**.
- [X] T050 [US3] Kiểm thử liên kết lịch sử và số lần thử trong ba ca sửa đạt, sửa trượt và bàn giao thiếu bằng chứng trong **`tests/integration/test_progress.py`**.
- [X] T051 [US3] Kiểm thử hợp đồng đọc snapshot lịch sử, từ chối bản sai lượt hoặc sai hash và bảo toàn đường mở bản hiện hành trong **`tests/integration/test_review_snapshot.py`**.
- [X] T052 [US3] Kiểm thử VS Code host khi mở bản hết hiệu lực và khi đích duyệt đổi trước lúc nộp chữ ký trong **`extensions/vscode-wsx/tests/host-suite.cjs`**.

## Giai đoạn 6 – US4. Tìm và phân biệt lượt bằng tên dễ đọc (P2)

**Mục tiêu** Nhận diện, sao chép và mở lại đúng lượt từ danh sách gần đây, kể cả lượt dùng UUID.

**Kiểm tra độc lập** Với trần 2, chạy cùng tác vụ từ hai cửa sổ và thấy hai mã, hai phiên hoạt động, hai worktree cùng bằng chứng và quyết định riêng. Mở lại sau khi khởi động VS Code, rồi thử lượt cũ theo UUID và lượt thiếu tên. Áp dụng SC-004.

- [X] T053 [US4] Chuẩn hóa việc định danh lượt bằng ngữ cảnh và mã. Áp dụng `data-model.md` (`Tham chiếu điều hướng.Workspace`, `Tham chiếu điều hướng.host`, `Tham chiếu điều hướng.state_dir`, `Tham chiếu điều hướng.run_id`) trong **`extensions/vscode-wsx/src/protocol.ts`**.
- [X] T054 [US4] Lưu danh sách mở gần đây và lựa chọn theo `workspaceState`, cập nhật tên và mốc mở, rồi xác minh kết nối trước khi khôi phục. Áp dụng `data-model.md` (`Tham chiếu điều hướng.tên`, `Tham chiếu điều hướng.mốc mở gần nhất`) trong **`extensions/vscode-wsx/src/runs.ts`**.
- [X] T055 [US4] Hiển thị danh sách gần đây và đường quay lại từ chi tiết, ưu tiên tên tác vụ hoặc feature, dùng tên tệp hoặc nhãn dự phòng khi thiếu tên, bổ sung ngữ cảnh khi trùng và cho sao chép mã gốc trong **`extensions/vscode-wsx/src/extension.ts`**.
- [X] T056 [US4] Kiểm thử hai lượt đồng thời của cùng tác vụ với trần 2 và kiểm tra worktree, đầu ra, gate và quyết định gắn đúng từng mã trong **`tests/integration/test_scheduler.py`**.
- [X] T057 [US4] Kiểm thử VS Code host cho khôi phục danh sách và lựa chọn, tìm bằng UUID cũ, tên dự phòng, sao chép mã gốc và trùng mã giữa hai kho trong **`extensions/vscode-wsx/tests/host-suite.cjs`**.

## Giai đoạn 7 – Hoàn thiện và nghiệm thu xuyên suốt

**Mục tiêu** Có hướng dẫn vận hành, chuyển đổi và kết quả nghiệm thu có thể đối chiếu.

- [X] T058 [P] Cập nhật hướng dẫn vận hành runner cho hạ trần, cấu hình hàng chờ, duy trì và chẩn đoán `dispatch` trên host, chuyển đổi kho 003/004 và pilot v2 trong **`README.md`**.
- [X] T059 [P] Cập nhật hướng dẫn extension cho fixture chung, các hành động trên cây, mở lịch sử và khả năng tương thích CLI trong **`extensions/vscode-wsx/README.md`**.
- [X] T060 Kiểm tra migration trên kho 003/004 và đóng gói VSIX theo hướng dẫn. Ghi phiên bản, hash và kết quả trong **`specs/005-wsx-workflow-navigation/quickstart.md`**.
- [ ] T061 Nghiệm thu điều hướng, tiến trình và lịch sử theo SC-001 đến SC-003. Ghi môi trường, số thao tác, mốc đo và kết quả trong **`specs/005-wsx-workflow-navigation/quickstart.md`**.
- [ ] T062 Nghiệm thu đồng thời và hàng chờ theo SC-004, SC-005. Ghi mã lượt, phiên, worktree, kết quả kiểm tra chế độ thật và các mục còn chờ xác minh trong **`specs/005-wsx-workflow-navigation/quickstart.md`**.

## Phụ thuộc và thứ tự thực hiện

- Giai đoạn 1 → Giai đoạn 2 → US1 → US2 → US3 → US4 → Giai đoạn 7. US2 dùng bản đọc và cơ chế quan sát của US1. US3 mở rộng dữ kiện bước của US2. US4 dùng mã và ngữ cảnh của US1, tích hợp sau US3 vì dùng chung cây và tệp kiểm thử host.
- Trong mỗi giai đoạn, thực hiện theo thứ tự mã. Các việc `[P]` trong cùng giai đoạn có thể bắt đầu đồng thời khi giai đoạn đó sẵn sàng. Hợp đồng đã duyệt là đầu vào chung cho phần CLI và extension.
- Thực hiện các ca tự động sau phần triển khai tương ứng. Xác nhận từng câu chuyện bằng tiêu chí độc lập trước khi triển khai phần tiếp theo. Mỗi phiên song song dùng worktree riêng trong giới hạn `max_sessions` theo hiến chương.

### Ví dụ thực hiện song song

- **Chuẩn bị** T001 cập nhật fixture đồng thời với T002 kiểm tra manifest.
- **Nền tảng** T003, T004 và T005 lần lượt xử lý migration, kiểm tra cấu hình đường dẫn và khóa trên ba tệp riêng.
- **US1** T013 chuẩn bị fixture dùng chung đồng thời với T014 giải mã phản hồi CLI.
- **US2** T034 bổ sung ánh xạ adapter đồng thời với T035 mở rộng bộ giải mã các bước.
- **US3** T042 bổ sung phép đọc snapshot lịch sử đồng thời với T043 bổ sung kiểu lịch sử phía extension.
- **US4** Sau T055, có thể chạy độc lập ca runner T056 và ca VS Code host T057 trên các kho thử nghiệm riêng. Các bước tích hợp giao diện T053–T055 đi theo thứ tự.
- **Hoàn thiện** T058 và T059 cập nhật hai hướng dẫn trên hai tệp riêng.

## Chiến lược triển khai

1. Hoàn thành chuẩn bị, nền tảng và US1 để có MVP điều hướng theo ngữ cảnh và khởi chạy qua hàng chờ. Nghiệm thu SC-001 và SC-005 trên fixture bằng bản đọc cấp lượt. US2 mới bổ sung cây sáu bước và nghiệm thu SC-002.
2. Giao lần lượt US2 và US3. Đối chiếu mốc thời gian, dữ liệu cũ, trạng thái theo bước và lịch sử với bản đọc của runner.
3. Giao US4 sau khi có cây tiến trình và lịch sử. Xác nhận mở lại đúng lượt qua hai cửa sổ, rồi chạy nghiệm thu và ghi kết quả theo hướng dẫn.
