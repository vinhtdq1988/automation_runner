# Nghiên cứu thiết kế 006

## Danh tính và giao dịch

- **Quyết định** Lưu danh mục và liên kết lượt tại kho SQLite do CLI quản lý. Mã spec và tác vụ do runner cấp, độc lập với tên hiển thị. Ngữ cảnh gồm workspace hoặc repo đã xác minh, host, chế độ và `state_dir` chuẩn hóa. Kiểm tra sửa, khôi phục, lưu trữ và nhận lượt trong cùng ranh giới giao dịch.
- **Lý do** `StateStore.accept_run` đã dùng giao dịch để cấp mã lượt và khử trùng yêu cầu. Dùng cùng kho cho phép kiểm tra lưu trữ và tiếp nhận đồng thời từ hai cửa sổ. Tham chiếu lượt đã tạo cần giữ cả đầu vào gốc và liên kết hiện hành.
- **Phương án đã cân nhắc** `workspaceState` phù hợp cho lựa chọn gần nhất theo cửa sổ. Một tệp JSON dùng chung sẽ cần cơ chế đồng bộ riêng với giao dịch nhận lượt. [StateStore](../../src/wsx/state.py) · [Bảng wsx 005](../005-wsx-workflow-navigation/contracts/workflow-navigation.md)

## Xem trước và xác nhận kế hoạch

- **Quyết định** Kế hoạch là bản bất biến từ cấu hình nguồn và bước đã phân giải, với mã phiên bản và hash chuẩn hóa. Hash bao gồm nguồn/đích spec, commit, cấu hình tác vụ, hồ sơ, workflow, phiên bản gate, giới hạn và chính sách cấp worktree. Mỗi lần **Chạy** kiểm tra lại các điều kiện và đính kèm đúng bản kế hoạch trong giao dịch nhận lượt. Thay đổi đầu vào tạo bản xem trước mới để người dùng xác nhận.
- **Lý do** Runner đã lưu dữ liệu nguồn và dữ liệu hiệu lực riêng. Mã lượt và worktree chỉ được cấp sau tiếp nhận, nên bản xem trước ghi chính sách và đích tương đối thay cho đường dẫn một worktree chưa tồn tại. Slot khả dụng được quyết định tại lúc điều phối.
- **Phương án đã cân nhắc** Dựng kế hoạch từ danh sách bước cố định trong extension có thể lệch với gate và quyền trên host. Tự làm mới kế hoạch khi gửi chạy làm mất liên hệ với bản người dùng vừa xác nhận. [Adapter Spec Kit](../../src/wsx/adapters/speckit.py) · [Điều phối 005](../../src/wsx/scheduler.py)

## Đặc tả đã có và đích xung đột

- **Quyết định** Chốt spec có sẵn tại commit cơ sở bằng đường dẫn tương đối và hash nội dung. Nếu tệp ở cùng đích và trùng bản đã chốt, runner dùng nó làm nguồn. Nếu khác đích và đích trống, runner đưa bản đã chốt vào worktree được cấp bằng thao tác được kiểm soát. Bước `specify` ghi nhận nguồn qua gate và mở `review-spec` cho snapshot chính xác. Adapter khai báo rõ chế độ nhập. Trường mở rộng của workflow lưu theo cách đọc được bản cũ. Gate trượt do bản nguồn cố định cần bàn giao để sửa đầu vào và lập kế hoạch mới. Kiểm tra xung đột với các đầu ra trước khi chạy và tại thời điểm có thể ghi. Trong 006, xử lý xung đột bằng tác vụ có đích trống, được lập và xác nhận lại.
- **Lý do** Luồng hiện có trao snapshot đã duyệt cho bước `plan`. Giữ quy trình này giúp truy vết nguồn và quyền duyệt. Chốt từ commit cơ sở cho phép dựng lại dữ liệu trong worktree của lượt. Nếu bản mong muốn còn nằm ngoài commit, người vận hành cần đưa bản đó vào commit cơ sở được phê duyệt rồi lập lại kế hoạch.
- **Phương án đã cân nhắc** Gọi `speckit-specify` trên tệp có sẵn làm phát sinh khả năng ghi đè. Tự bỏ qua `review-spec` làm mất xác nhận phiên bản. Cơ chế cấp quyền ghi đè từng tệp cần hợp đồng phê duyệt riêng. [Gate tài liệu](../../src/wsx/gates/documents.py) · [Runner 003](../003-wsx-sequential-runner/spec.md)

- **Ranh giới ghi** Điều kiện đích trống được thực thi ngay trong thao tác công bố nguyên tử. Bản sửa thuộc lượt cần quyền ghi riêng và kiểm tra bản trước dưới khóa công bố. Nhật ký lưu trước khi ghi giúp khôi phục nhóm tài liệu sau gián đoạn. Runner chặn gate khi chưa xác minh đủ nhóm. [Hợp đồng công bố](contracts/loop-management.md#công-bố-đầu-ra-tài-liệu)

## Dừng, đối chiếu và tiếp tục

- **Quyết định** Lưu trạng thái điều khiển cùng khóa yêu cầu và phiên bản quan sát. Sau khi chấp nhận dừng, ràng buộc các ranh giới mở phiên, cấp công việc mới và chuyển bước bằng kiểm tra trong kho. Dùng một khóa ngắn theo lượt ở ranh giới monitor mở phiên thật và ở thao tác nhận dừng. Kiểm tra cờ riêng trước lệnh mở phiên để lại khoảng trống cho hai thao tác chen nhau. Hoàn tất đối chiếu phần đã bắt đầu theo giới hạn hiện hành. Giữ biên nhận đã xác minh, dừng ở checkpoint có thể phục hồi và đóng đoạn thời gian điều phối trước khi báo `paused`. Tiếp tục dùng cùng mã, sổ giới hạn và phiên bản duyệt.
- **Lý do** Runner đã có ý định bền vững, đối chiếu phiên và gate, cùng biên nhận phục vụ tính thời gian và chi phí. Chỉ gửi tín hiệu dừng tiến trình chưa xác nhận được trạng thái worktree, kết quả và số phiên đã mở.
- **Ranh giới tiếp tục** Yêu cầu `continue` trong lúc `stop_requested` nhận `stop_in_progress`. Nếu chạm trần mà thiếu bằng chứng, bàn giao và giữ slot chưa xác minh để `max_sessions` tiếp tục phản ánh số phiên có thể còn chạy. [Mô hình trạng thái](data-model.md#chuyển-trạng-thái)
- **Phương án đã cân nhắc** Chờ giao diện đóng hoặc hủy tiến trình CLI không tạo mốc phục hồi. Chờ toàn bộ một bước chuyển xong mới ghi yêu cầu cho phép lượt tiến xa hơn đích người dùng đã chọn. [Runner](../../src/wsx/runner.py) · [Phục hồi](../../src/wsx/recovery.py) · [Sổ giới hạn](../../src/wsx/limits.py)

## Sơ đồ, lịch sử và tương thích

- **Quyết định** Giữ lệnh đọc 005 và thêm phản hồi tiến trình phiên bản mới qua lựa chọn tường minh. Bản mới bổ sung quyết định, nguồn và tham chiếu bằng chứng đã ghi. Cây danh mục dẫn tới lượt và sơ đồ trong webview. Truy cập bằng chứng qua CLI được ràng buộc bằng mã lượt. Thao tác duyệt tiếp tục dùng đúng `target_id` và `version_digest`.
- **Lý do** `progress.py` đã tách phiên, gate và lịch sử duyệt. Dữ liệu cũ có thể thiếu một số biên nhận. Extension hiện đối chiếu ngữ cảnh, phiên bản quan sát và giới hạn quyền của VS Code.
- **Phương án đã cân nhắc** Ghép lịch sử từ log phía extension có thể suy diễn nhầm thứ tự và làm sai số lần thử. Tạo một API web riêng làm tăng thêm đường cấp quyền và vận hành. [Tiến trình runner](../../src/wsx/progress.py) · [Extension](../../extensions/vscode-wsx/src/extension.ts)

- **Nâng cấp kho** Dùng lệnh có xác nhận dừng writer và giữ khóa điều phối trước khi đổi schema trong một giao dịch. Lệnh đọc cũ vẫn hoạt động trong thời gian chuẩn bị. Sau khi xác minh điều kiện, lệnh nâng cấp có thể chạy lại trên cùng kho. [Hợp đồng nâng cấp](contracts/loop-management.md#nâng-cấp-kho-trạng-thái)

## Đối chiếu với ranh giới đang có trong mã

- **Quyết định** Dùng biên nhận nhập và snapshot riêng đối với spec có sẵn. Gate và đường phục hồi xác minh commit, đường dẫn, hash và biên nhận nhập. Bước duyệt vẫn dùng snapshot qua cơ chế hiện hành.
- **Lý do** `reserve_gate` và đường phục hồi gate hiện dựa vào biên nhận phiên đã kết thúc. Hai nguồn bằng chứng phải được xác minh theo đúng loại trước khi tạo đích duyệt.
- **Phương án đã cân nhắc** Ghi một lần thử AI tổng hợp sẽ làm sai số phiên và ràng buộc bằng chứng. [Kho trạng thái](../../src/wsx/state.py) · [Phục hồi](../../src/wsx/recovery.py)

- **Quyết định** Đặt ranh giới mở phiên ở monitor thực sự tạo tiến trình và ranh giới mở gate ở lúc thực sự giao công việc. Đối chiếu phiên, gate và ý định cấp worktree đã bắt đầu. Khi xác minh một ý định mở phiên chưa thực thi, lưu checkpoint cho phép cấp lại và trả slot. Giữ kết quả đã xác minh của công việc đã bắt đầu để dùng tiếp theo chính sách 003.
- **Lý do** Khóa worker hiện giữ cả vòng đời. Monitor được tạo trước khi tiến trình phiên thật được mở. Nhánh hủy ý định hiện hành dùng khi bàn giao và có thể đóng vĩnh viễn ý định. Cần phân biệt nhánh đó với việc dừng có thể tiếp tục.
- **Phương án đã cân nhắc** Dùng khóa worker làm khóa tiếp nhận sẽ bắt yêu cầu dừng chờ worker. Chỉ kiểm tra cờ lúc giữ slot vẫn còn khoảng giữa cấp trước và mở thật. [Khóa lượt](../../src/wsx/run_lock.py) · [Monitor](../../src/wsx/codex_supervisor.py) · [Điều phối](../../src/wsx/scheduler.py)
