# Công việc 006 – Quản lý đặc tả và vòng lặp thực thi

**Đầu vào** [Đặc tả](spec.md) · [Kế hoạch](plan.md) · [Nghiên cứu](research.md) · [Mô hình dữ liệu](data-model.md) · [Hợp đồng](contracts/loop-management.md) · [Nghiệm thu](quickstart.md)

**Cách kiểm tra** Chạy bộ kiểm thử hồi quy hiện có và nghiệm thu từng user story sau khi triển khai. Cấu hình hiện hành đặt `test_first: false`. Đồ thị JSON ghi tiền đề trực tiếp. Chỉ bắt đầu task khi các tiền đề đã đạt. Khi runner chạy theo `depends_on`, tiền đề phải đạt gate và được merge vào nhánh cơ sở. Các việc `[P]` đủ tiền đề trong cùng giai đoạn có thể chạy song song, mỗi việc dùng một worktree riêng trong giới hạn `max_sessions`.

## Giai đoạn 1 – Chuẩn bị

- [X] T001 Chạy bộ kiểm thử runner và extension hiện có theo mục 1 của quickstart. Ghi phiên bản công cụ, kết quả ban đầu và ca cần môi trường VS Code Desktop trong `specs/006-wsx-loop-management/quickstart.md` (SC-005).
- [X] T002 Chuẩn bị fixture mẫu cho các ca existing-spec, destination-conflict, retry-once và stop-boundaries theo quickstart trong `tests/fixtures/wsx_demo.py`. Ca destination-conflict xuất hai cấu hình hợp lệ cùng repo và commit, với hai `feature_dir` cố định do fixture khai báo. Xác minh chính xác hai cấu hình được cấp và phạm vi từng worktree. Đồng bộ commit cơ sở với hồ sơ, dành ngân sách cho đúng một lần thử lại, cung cấp điểm đồng bộ có thời hạn và hướng dẫn nhả điểm chờ (SC-002, SC-003, SC-004).

## Giai đoạn 2 – Nền tảng

- [X] T003 [P] Triển khai `migrate-state --legacy-writers-stopped` và kiểm tra `migration_required` trong `src/wsx/cli.py`. Khởi tạo kho mới ở schema 2. Với kho schema 0/1, giữ khóa điều phối, đối chiếu phiên, worker và slot rồi nâng cấp nguyên tử trong `src/wsx/state.py`. Giữ mã lượt, sự kiện, snapshot và biên nhận. Trong `tests/integration/test_scheduler.py`, thử thiếu cờ, kho bận, thiếu bằng chứng, lỗi giữa giao dịch, chạy lại, và nâng cấp thành công từ từng schema. Đối chiếu đầu ra v1 trước và sau nâng cấp theo hợp đồng (FR-010, SC-005).
- [X] T004 [P] Dùng lại cơ chế dò CLI và truyền danh sách đối số trong `extensions/vscode-wsx/src/protocol.ts`. Dò năng lực 006 theo từng kết nối, giữ lỗi JSON có cấu trúc và phân biệt lỗi đã xác nhận với mất phản hồi. Giữ đường đọc 003–005 (FR-010, SC-005).
- [X] T005 Chuẩn hóa và xác minh ngữ cảnh repo, workspace, chế độ và thư mục trạng thái trong `src/wsx/cli.py`, gắn ngữ cảnh với kết nối đã chọn trong `extensions/vscode-wsx/src/setup.ts` và lưu định danh tại `src/wsx/state.py`. Dùng lại kết nối đã lưu của khung Cài đặt khi workspace và host khớp. Áp dụng Context.context_id, Context.workspace, Context.execution_host, Context.mode và Context.state_dir theo [data-model.md](data-model.md) (FR-001, FR-010, FR-011).
- [X] T006 Thêm kho biên nhận dùng chung trong `src/wsx/state.py`. Tra lần nhận trước rồi mới so phiên bản, từ chối cùng mã có dấu đầu vào khác và gắn kết quả cùng giao dịch ghi. Áp dụng WriteRequest.request_id, WriteRequest.context_id, WriteRequest.run_id, WriteRequest.action, WriteRequest.input_digest, WriteRequest.expected_revision và WriteRequest.outcome theo [data-model.md](data-model.md) (FR-010, SC-005).

## Giai đoạn 3 – US1. Quản lý các spec và tác vụ trong một danh sách (P1, MVP)

**Mục tiêu** Tìm, mở, chỉnh sửa, lưu trữ và khôi phục đúng mục, đồng thời truy được lượt và đầu vào gốc.

**Kiểm tra độc lập** Tạo hai spec trùng tên ở hai workspace và gắn một lượt 005 có sẵn. Tìm theo tên hoặc mã, lọc tới đúng lượt, đổi tên hiển thị của spec và tác vụ, rồi cập nhật liên kết tác vụ. Sau mỗi thay đổi, mở lại lượt bằng mã gốc và đối chiếu đầu vào. Lưu trữ và khôi phục mục đã kết thúc. Thử lưu trữ mục có lượt chưa kết thúc và đối chiếu mã lượt đang chặn. Đo tiêu chí 4/5 người chọn đúng trong 30 giây theo SC-001.

- [X] T007 [P] [US1] Thêm giao dịch danh mục và liên kết lịch sử trong `src/wsx/catalog.py`. Cấp mã ổn định, kiểm tra quan hệ cha và phạm vi đường dẫn, giữ phiên bản khi sửa. Áp dụng SpecEntry.spec_id, SpecEntry.context_id, SpecEntry.display_name, SpecEntry.source_kind, SpecEntry.source_path, SpecEntry.revision, SpecEntry.archived_at, TaskEntry.task_ref_id, TaskEntry.spec_id, TaskEntry.display_name, TaskEntry.task_path, TaskEntry.revision và TaskEntry.archived_at theo [data-model.md](data-model.md) (FR-001, FR-002).
- [X] T008 [P] [US1] Thêm kiểu dữ liệu và bộ đọc danh mục trong `extensions/vscode-wsx/src/catalog.ts` theo hợp đồng. Giữ mã mục, ngữ cảnh, lượt khớp bộ lọc, phiên bản mục và trạng thái liên kết chưa xác minh (FR-001, FR-010).
- [X] T009 [US1] Bổ sung tra cứu theo tên hoặc mã, lọc tới từng lượt, liên kết lượt cũ đã xác minh và lưu trữ hoặc khôi phục theo phạm vi mục trong `src/wsx/catalog.py`. Tuần tự hóa kiểm tra lượt chưa kết thúc với tiếp nhận, trả mã lượt đang chặn và giữ dấu lưu trữ riêng của mục con. Áp dụng RunLink.run_id, RunLink.spec_id, RunLink.task_ref_id, RunLink.plan_id, RunLink.input_identity, RunLink.link_kind và RunLink.linked_at theo [data-model.md](data-model.md) (FR-001, FR-002, SC-001, SC-005).
- [X] T010 [US1] Kết nối catalog-list và catalog-update với bộ xử lý danh mục, kiểm tra trường theo từng action, biên nhận yêu cầu và lỗi theo hợp đồng trong `src/wsx/cli.py`. Kiểm tra quyền mở từng đích và trả điều kiện sửa liên kết khi nguồn đổi, thiếu hoặc mất quyền (FR-001, FR-002, FR-010).
- [X] T011 [US1] Thêm cây danh mục, thao tác tìm, lọc, tạo, đổi tên hiển thị cho cả spec và tác vụ, đổi liên kết, lưu trữ, khôi phục và liên kết lượt cũ trong `extensions/vscode-wsx/src/extension.ts` và `extensions/vscode-wsx/package.json`. Hiện ngữ cảnh phân biệt mục trùng tên, lượt khớp bộ lọc và đường mở tới spec, tác vụ hoặc lượt đã xác minh. Sau khi đổi tên, giữ đường mở lượt cũ bằng mã gốc (FR-001, FR-002, SC-001).
- [X] T012 [US1] Dùng lại cơ chế mở lượt theo ngữ cảnh và mã trong `extensions/vscode-wsx/src/runs.ts`. Giữ khung Lịch sử vận hành truy cập được khi đang theo dõi lượt. Mở đúng mã và kho trong Vận hành, giữ lịch sử khi sửa danh mục và dùng đường mở lượt hiện có nếu CLI thiếu năng lực 006 (FR-001, FR-010, FR-011, SC-005, SC-006).

## Giai đoạn 4 – US2. Lập kế hoạch và theo dõi vòng lặp (P1)

**Mục tiêu** Lưu bản xem trước đúng đầu vào, mở bản kế hoạch phát triển đúng phiên bản và truy được nhánh thực tế tới bằng chứng.

**Kiểm tra độc lập** Dùng một tác vụ đã liên kết và các fixture có gate đạt, thử lại, sửa bản duyệt hoặc bàn giao. Mở lại kế hoạch để kiểm tra sáu bước, hai điểm duyệt và ba giới hạn. Đổi đầu vào để kiểm tra yêu cầu xác nhận lại. Đối chiếu spec nhập qua gate. Chạy ca đích xung đột có sẵn và ca T025 phát sinh xung đột trước lúc công bố. Cả hai ca phải có 0 lần ghi đè. Dùng một lượt mẫu 005 để thử sơ đồ và bản duyệt mà không cần tính năng dừng hoặc tiếp tục. Áp dụng SC-002 và SC-003.

- [X] T013 [P] [US2] Cung cấp thứ tự bước, tiêu chí gate, đầu ra, nhánh dự kiến và chế độ nhập spec từ một hợp đồng adapter trong `src/wsx/adapters/base.py` và `src/wsx/adapters/speckit.py`. Giữ khả năng đọc workflow cũ và giữ quy tắc xác minh hash pilot của 005 (FR-003, FR-004).
- [X] T014 [P] [US2] Thêm bộ đọc phản hồi kế hoạch, tiến trình v2, quyết định và bằng chứng theo hợp đồng trong `extensions/vscode-wsx/src/protocol.ts`. Kiểm tra dữ liệu mẫu v1/v2, giá trị `null` và lịch sử không đầy đủ trong `extensions/vscode-wsx/tests/protocol.test.ts` (FR-003, FR-004, FR-005, FR-010).
- [X] T015 [US2] Tạo bản xem trước bất biến, lưu, mở lại và xác nhận theo dấu đầu vào trong `src/wsx/catalog.py`. Kiểm tra nguồn thuộc repo, kiểu tệp Git, vị trí dự kiến, quyền và đích. Dùng chính sách adapter, loại tên hiển thị khỏi dấu thực thi và trả lý do cho bản lỗi thời. Áp dụng ExecutionPlan.plan_id, ExecutionPlan.spec_id, ExecutionPlan.task_ref_id, ExecutionPlan.input_digest, ExecutionPlan.created_at, ExecutionPlan.confirmed_at, ExecutionPlan.inputs, ExecutionPlan.steps, ExecutionPlan.limits, ExecutionPlan.source và ExecutionPlan.destination theo [data-model.md](data-model.md) (FR-003, FR-004, SC-002).
- [X] T016 [US2] Kết nối execution-plan và confirm-plan trong `src/wsx/cli.py`, giữ nguyên kiểm tra ngữ cảnh, phiên bản, quyền và biên nhận. Với xung đột, trả `destination_conflict` cùng đích bị chặn và yêu cầu lập, xác nhận lại kế hoạch với cấu hình tác vụ có đích mới (FR-003, FR-004, FR-010).
- [X] T017 [US2] Tiếp nhận kế hoạch đã xác nhận qua enqueue trong `src/wsx/cli.py`, `src/wsx/scheduler.py` và `src/wsx/state.py`. Đối chiếu lại đầu vào, quyền, đích và trạng thái danh mục ngay trong ranh giới tiếp nhận. Gắn mã cùng kế hoạch vào biên nhận nguyên tử và cấp worktree theo cấu hình hiệu lực của lượt. Giữ cả cú pháp, mã thoát và dữ liệu v1 của `enqueue --task` theo hợp đồng (FR-003, FR-004, FR-007, FR-010).
- [X] T018 [US2] Bảo vệ đích tại ranh giới chuẩn bị và công bố thực tế trong `src/wsx/linux_profile.py`, `src/wsx/runner.py`, `src/wsx/recovery.py` và `src/wsx/state.py`. Ghi tệp mới bằng thao tác nguyên tử có điều kiện đích trống. Với bản sửa thuộc lượt, kiểm tra quyền ghi riêng, danh tính và hash bản trước dưới khóa công bố trước khi thay tệp nguyên tử. Áp dụng DocumentPublication.run_id, DocumentPublication.step_id, DocumentPublication.operation_id, DocumentPublication.entries và DocumentPublication.outcome theo [data-model.md](data-model.md). Đối chiếu công bố dở dang trước khi mở gate hoặc đích duyệt. Giữ tệp xung đột và bằng chứng phần đã ghi. Trả `destination_conflict` cùng đích bị chặn hoặc bàn giao khi thiếu bằng chứng (FR-004, SC-002).
- [X] T019 [US2] Nhập bản spec đã chốt qua cơ chế công bố T018 nếu khác đích, lưu biên nhận riêng và đưa snapshot vào gate đặc tả, sau đó mở đúng đích review-spec. Cập nhật đường phục hồi gate theo loại nguồn trong `src/wsx/runner.py`, `src/wsx/state.py`, `src/wsx/recovery.py` và `src/wsx/gates/documents.py`. Áp dụng SpecImport.run_id, SpecImport.step_id, SpecImport.source_commit, SpecImport.source_path, SpecImport.source_digest và SpecImport.snapshot_ref theo [data-model.md](data-model.md). Bàn giao khi nguồn cố định trượt gate và chỉ cấp snapshot đã duyệt cho bước plan (FR-004, FR-006, SC-002, SC-003).
- [X] T020 [US2] Lưu và đọc lại quyết định chuyển bước, thử lại, chờ duyệt, hoàn tất và bàn giao từ runner trong `src/wsx/runner.py` và `src/wsx/progress.py`. Gắn phản hồi gate vào phiên thử lại, giữ các giới hạn của 003 và phân biệt kiểm tra lại hay sửa bản duyệt với phiên mới. Hiển thị bản duyệt có hiệu lực và phần lịch sử còn thiếu. Áp dụng DecisionEvent.run_id, DecisionEvent.step_id, DecisionEvent.attempt_id, DecisionEvent.gate_execution_id, DecisionEvent.event_id, DecisionEvent.result, DecisionEvent.decision, DecisionEvent.reason và DecisionEvent.evidence_ids theo [data-model.md](data-model.md) (FR-005, FR-006, SC-003).
- [X] T021 [US2] Xuất progress v2 và lệnh evidence trong `src/wsx/cli.py`. Giữ phản hồi v1 mặc định. Trước khi trả nội dung, kiểm tra quan hệ ngữ cảnh, lượt, gate hoặc lần thử, loại bằng chứng, hash và giới hạn kích thước qua `src/wsx/state.py` (FR-005, FR-010, SC-003).
- [X] T022 [US2] Thêm bản xem trước, lưu, mở lại và xác nhận kế hoạch theo đúng cặp spec và tác vụ trong `extensions/vscode-wsx/src/catalog.ts` và `extensions/vscode-wsx/src/extension.ts`. Hiện nguồn, đích, các bước, điểm duyệt, điều kiện chặn và hành động lập lại khi đầu vào đổi (FR-003, FR-004, SC-002).
- [X] T023 [US2] Dựng sơ đồ HTML/CSS có nhãn và điều hướng bàn phím trong `extensions/vscode-wsx/src/loopView.ts` và nối cây tiến trình trong `extensions/vscode-wsx/src/extension.ts`. Dẫn từ lượt tới bước, lần thử hoặc gate, bằng chứng và lý do kết thúc. Giới hạn tài nguyên webview, thoát dữ liệu khi dựng HTML và xác minh lại đích khi nhận thao tác mở (FR-005, SC-003).
- [X] T024 [US2] Dùng luồng snapshot và ký hiện hành trong `extensions/vscode-wsx/src/reviews.ts`. Mở kế hoạch phát triển đúng đích và dấu phiên bản, xem bản hết hiệu lực qua lịch sử và cập nhật đích khi runner trả phiên bản khác (FR-004, FR-005, SC-003).

### Kiểm thử tích hợp

- [X] T025 [US2] Trong `tests/integration/test_destination_conflict.py`, thử xung đột trước kiểm tra cuối và tệp xuất hiện sau kiểm tra nhưng trước thao tác ghi mới có điều kiện. Đối chiếu hash tệp xung đột, lỗi và việc không mở gate. Ngắt worker sau khi ghi một tệp trong nhóm và trước khi ghi biên nhận cuối. Khởi động lại với hai biến thể đích còn hợp lệ hoặc đã xung đột, đối chiếu nhật ký, số lần ghi, biên nhận, gate và bàn giao. Dùng cấu hình thứ hai của T002 để lập, xác nhận lại và chạy thành công. Trong `tests/integration/test_linux_isolation.py`, kiểm tra công bố bản sửa thuộc lượt và từ chối ghi nếu chưa chứng minh được quyền ghi riêng (FR-004, SC-002).

## Giai đoạn 5 – US3. Chạy, dừng và tiếp tục từ đúng spec (P1)

**Mục tiêu** Điều khiển đúng một lượt, giữ trạng thái đã xác minh qua gián đoạn và bảo toàn tiến trình của các lượt khác.

**Kiểm tra độc lập** Dùng hai spec có lượt riêng và một lượt chờ slot. Dừng ở bốn trạng thái theo SC-004. Sau khi mở lại bảng, tiếp tục cùng mã, đối chiếu checkpoint, quyền, mức giới hạn và điều kiện duyệt. Thử hết slot, mất phản hồi, hai cửa sổ và lượt cũ theo SC-005. Chạy T037 để kiểm tra lệnh dừng sát lúc hoàn tất hoặc duyệt, phục hồi worker và từ chối yêu cầu dựa trên trạng thái cũ.

- [X] T026 [P] [US3] Thêm khóa ngắn theo lượt cho ranh giới nhận dừng và mở công việc thực tế trong `src/wsx/run_lock.py`. Giữ khóa vòng đời của worker và quy tắc khóa trên các host được hỗ trợ (FR-008, FR-010).
- [X] T027 [P] [US3] Thêm bộ đọc biên nhận chạy và điều khiển, phiên bản quan sát, trạng thái hiện hành và mốc dừng trong `extensions/vscode-wsx/src/protocol.ts`. Giữ biên nhận gốc và bản quan sát hiện hành khi phản hồi phát lại có cả hai (FR-007, FR-008, FR-009, FR-010).
- [X] T028 [US3] Lưu yêu cầu dừng hoặc tiếp tục tại `src/wsx/state.py`. Tăng phiên bản quan sát trong cùng giao dịch ghi thay đổi điều khiển hoặc tiến trình, gồm chuyển bước, đổi đích duyệt và thay đổi trạng thái từ hàng chờ hoặc phục hồi. Với yêu cầu mới, so phiên bản và ghi kết quả trong cùng giao dịch. Yêu cầu phát lại vẫn tra biên nhận trước khi so phiên bản. Chặn giữ slot mới, mở gate mới, chuyển bước và áp dụng quyết định duyệt khi cờ dừng có hiệu lực. Giữ đường ghi biên nhận và mức đã dùng. Áp dụng RunControl.run_id, RunControl.stop_state, RunControl.observation_revision, RunControl.stop_request_id và RunControl.pause_checkpoint theo [data-model.md](data-model.md) (FR-008, FR-009, FR-010, SC-005).
- [X] T029 [US3] Dùng khóa ngắn ở điểm thực sự mở phiên của monitor và điểm giao gate trong `src/wsx/codex_supervisor.py`, `src/wsx/supervisor.py` và `src/wsx/runner.py`. Áp dụng cùng ranh giới cho `tests/fixtures/wsx_demo.py`. Đối chiếu ý định còn bất định trước khi xác nhận dừng, kể cả khi worker kết thúc giữa lúc nhận yêu cầu và lúc đọc biên nhận (FR-008, SC-004).
- [X] T030 [US3] Hoàn tất mốc dừng trong `src/wsx/runner.py`, `src/wsx/recovery.py` và `src/wsx/state.py` sau khi đối chiếu phiên, gate, ý định cấp worktree, quyết định duyệt và công bố đầu ra đang diễn ra. Khi mốc dừng giữ phần công bố dở dang đã xác minh, lưu tham chiếu để phục hồi cùng lượt. Chỉ trả slot khi xác minh được ý định chưa mở hoặc phiên đã kết thúc. Nếu chạm trần khi còn thiếu bằng chứng, bàn giao với lý do giới hạn, giữ slot chưa xác minh và không tạo mốc dừng. Giữ kết quả khi lượt đã kết thúc trước yêu cầu. Áp dụng PauseCheckpoint.run_id, PauseCheckpoint.checkpoint_version, PauseCheckpoint.step_id, PauseCheckpoint.source_step_id, PauseCheckpoint.operation_refs, PauseCheckpoint.review_refs và PauseCheckpoint.evidence_ids theo [data-model.md](data-model.md) (FR-008, FR-009, SC-004).
- [X] T031 [US3] Hạch toán biên nhận đã xác minh và đóng đoạn tính giờ tại mốc dừng trong `src/wsx/limits.py`. Khôi phục mức đã dùng khi tiếp tục, chỉ mở đoạn thời gian mới khi công việc tính giờ bắt đầu, hạch toán phiên thực sự đã mở theo 003. Áp dụng PauseCheckpoint.usage và PauseCheckpoint.active_time_boundary theo [data-model.md](data-model.md) (FR-008, FR-009, SC-004).
- [X] T032 [US3] Kiểm tra lại quyền, đầu vào, ngân sách và bằng chứng khi tiếp tục trong `src/wsx/runner.py` và `src/wsx/recovery.py`. Dùng gate đã xác minh khi còn hợp lệ, giữ đúng đích duyệt và xét luồng resume-evidence theo thẩm quyền 003. Với `stop_requested`, chặn `resume` và lưu biên nhận `blocked` với `stop_in_progress` cho `continue` hợp lệ trong giao dịch của T028. Phát lại trả đúng biên nhận đã lưu (FR-008, FR-009, FR-010).
- [X] T033 [US3] Lọc hàng chờ theo trạng thái điều khiển trong `src/wsx/scheduler.py`. Giữ mã và thứ tự tiếp nhận theo quy tắc 005. Khi khởi động lại, đối chiếu lượt đang dừng, giữ lượt đã dừng, trả slot khi có bằng chứng, rồi xét các lượt đủ điều kiện dưới max_sessions. Với lượt dừng trước cấp worktree, phục hồi từ trước cấp (FR-007, FR-008, FR-009, SC-004, SC-005).
- [X] T034 [US3] Nối stop, continue, resume và resume-evidence tại `src/wsx/cli.py` với khóa ngắn, quyền và biên nhận. Tại `src/wsx/reviews.py`, giữ kết quả đã áp dụng hợp lệ và yêu cầu quyết định chưa áp dụng đi qua đúng đích khi tiếp tục. Bổ sung trạng thái điều khiển, lý do, mốc và việc làm tiếp theo vào bản đọc v2 trong `src/wsx/progress.py` (FR-008, FR-009, FR-010).
- [X] T035 [US3] Lưu yêu cầu đang chờ theo host, workspace, kho, ngữ cảnh, đích và hành động trong `extensions/vscode-wsx/src/runs.ts`. Phát lại cùng mã và tải tin gốc sau khi mất phản hồi hoặc mở lại VS Code. Kiểm tra đúng ngữ cảnh và bỏ phản hồi cũ, giữ mốc xác nhận gần nhất khi mất kết nối (FR-007, FR-010, SC-005).
- [X] T036 [US3] Nối Chạy, Dừng và Tiếp tục vào bảng spec và chi tiết lượt trong `extensions/vscode-wsx/src/extension.ts` và `extensions/vscode-wsx/package.json`. Chạy với đúng kế hoạch đã xác nhận và mở mã vừa nhận. Hiện mã đích, Đang dừng, Đã dừng, mốc, lý do chờ và bản duyệt tiếp theo theo runner. Khóa hành động khi dữ liệu cũ, đích chưa xác minh hoặc thiếu quyền (FR-007, FR-008, FR-009, FR-010).

### Kiểm thử tích hợp

- [X] T037 [US3] Bổ sung kiểm thử tích hợp trong `tests/integration/test_run_control.py` theo mục 4 của quickstart. Dùng điểm đồng bộ có thời hạn để thử dừng sát khi phiên hoặc gate hoàn tất, sát quyết định duyệt và khi worker gián đoạn lúc cấp worktree hoặc đang dừng. Đối chiếu số phiên và bước, biên nhận, mốc và quyết định duyệt. Thử `continue` khi còn `stop_requested`, phát lại biên nhận `stop_in_progress` và tiếp tục bằng mã yêu cầu mới sau khi có mốc. Với mỗi trần thời gian và chi phí, thử chạm trần khi phiên chưa xác minh, đối chiếu `handed_off`, mốc rỗng, lý do và việc giữ slot qua khởi động lại. Chỉ trả slot khi có bằng chứng. Mô phỏng hai cửa sổ giữ cùng bản đọc rồi để runner tự chuyển bước hoặc đổi đích duyệt. Với từng thay đổi, xác nhận yêu cầu mới dùng phiên bản cũ trả `stale_revision`, lý do và trạng thái hiện hành mà không đổi lượt (FR-008, FR-009, FR-010, SC-004, SC-005).

## Giai đoạn 6 – Hoàn thiện và nghiệm thu

- [X] T038 [P] Cập nhật hướng dẫn vận hành, nâng cấp kho và xử lý bàn giao trong `README.md` (FR-006, FR-009, SC-005).
- [X] T039 [P] Cập nhật hướng dẫn dùng danh mục, sơ đồ và điều khiển theo lượt, gồm khả năng tương thích CLI, trong `extensions/vscode-wsx/README.md` (FR-001, FR-005, FR-010).
- [X] T040 Chạy lại bộ hồi quy, gồm các ca tích hợp T003, T025 và T037, rồi nghiệm thu SC-001 đến SC-006 theo `specs/006-wsx-loop-management/quickstart.md`. Ghi kết quả từng ca, phiên bản CLI/VSIX, kết quả nâng cấp từ từng schema cũ, các ca hai cửa sổ và kết quả trên host đã được phê duyệt. Ghi rõ phần chờ xác minh nếu môi trường nghiệm thu chưa sẵn sàng (SC-001, SC-002, SC-003, SC-004, SC-005, SC-006).

## Phụ thuộc và thứ tự thực hiện

Chuẩn bị → Nền tảng → US1 → US2 → US3 → Nghiệm thu. US2 dùng spec và tác vụ từ US1. US3 dùng bản kế hoạch xác nhận và tiếp nhận lượt từ US2. Kiểm tra riêng từng user story ở cuối giai đoạn, dùng lượt 005 hoặc fixture đã chuẩn bị khi cần lịch sử mẫu.

```json
{
  "T001": [],
  "T002": ["T001"],
  "T003": ["T002"],
  "T004": ["T002"],
  "T005": ["T003", "T004"],
  "T006": ["T005"],
  "T007": ["T006"],
  "T008": ["T006"],
  "T009": ["T007"],
  "T010": ["T009"],
  "T011": ["T008", "T010"],
  "T012": ["T011"],
  "T013": ["T012"],
  "T014": ["T012"],
  "T015": ["T013"],
  "T016": ["T015"],
  "T017": ["T016"],
  "T018": ["T017"],
  "T019": ["T018"],
  "T020": ["T019"],
  "T021": ["T020"],
  "T022": ["T014", "T021"],
  "T023": ["T022"],
  "T024": ["T023"],
  "T025": ["T024"],
  "T026": ["T025"],
  "T027": ["T025"],
  "T028": ["T026"],
  "T029": ["T028"],
  "T030": ["T029"],
  "T031": ["T030"],
  "T032": ["T031"],
  "T033": ["T032"],
  "T034": ["T033"],
  "T035": ["T027", "T034"],
  "T036": ["T035"],
  "T037": ["T036"],
  "T038": ["T037"],
  "T039": ["T037"],
  "T040": ["T038", "T039"]
}
```

### Ví dụ thực hiện song song

- **Nền tảng** T003 nâng schema trong khi T004 bổ sung dò năng lực CLI.
- **US1** T007 xử lý giao dịch danh mục trong khi T008 định nghĩa kiểu phản hồi danh mục.
- **US2** T013 hoàn thiện hợp đồng adapter trong khi T014 bổ sung bộ đọc theo hợp đồng đã lập.
- **US3** T026 định nghĩa khóa ngắn theo lượt trong khi T027 bổ sung bộ đọc biên nhận điều khiển.
- **Hoàn thiện** T038 và T039 cập nhật hai hướng dẫn trên hai tệp riêng sau khi US3 đạt. T040 chạy sau khi cả hai việc hoàn tất.

## Chiến lược triển khai

1. Giao MVP gồm giai đoạn chuẩn bị, nền tảng và US1. Dùng dữ liệu 005 để kiểm tra mở đúng lượt theo mã gốc, lưu trữ và khôi phục danh mục.
2. Giao US2 sau khi xác nhận danh mục hoạt động. Chạy T025 để xác nhận rào bảo vệ đích trước khi bàn giao US2. Nghiệm thu bản kế hoạch, bản duyệt và sơ đồ từ bằng chứng.
3. Giao US3 với luồng chạy, dừng và tiếp tục theo lượt sau khi T037 đạt. Chạy nghiệm thu xuyên suốt ở T040, lưu kết quả và thực hiện các bước cần phê duyệt theo hiến chương.
