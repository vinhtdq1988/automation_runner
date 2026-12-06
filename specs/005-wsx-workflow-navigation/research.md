# Nghiên cứu thiết kế 005

## 1. Điều phối bền vững trên host thực thi

- **Quyết định** Dùng một tiến trình điều phối wsx độc lập trên mỗi thư mục trạng thái. Extension gửi yêu cầu qua CLI và đọc tiến trình. Tiến trình điều phối dùng khóa theo thư mục trạng thái, chọn công việc đủ điều kiện theo thứ tự lưu và giám sát các worker theo lượt. SQLite dùng giao dịch ghi ngắn `BEGIN IMMEDIATE` cho cấp mã, nhận yêu cầu và giữ chỗ mở phiên. Cấu hình tin cậy của thư mục trạng thái đặt `max_sessions`. [Giao dịch SQLite](https://www.sqlite.org/lang_transaction.html).
- **Lý do** `Runner.start` hiện giữ khóa riêng từng lượt trong suốt vòng chạy. Khóa đó ngăn tiếp tục cùng lượt từ hai nơi. Trần tổng cần được kiểm tra trong `reserve_session` cùng lần ghi ý định để mọi bước AI, lượt tiếp tục và lần thử mới đều đi qua một điểm. Sau khi lưu yêu cầu, worker có thể mở đúng lượt kể cả khi VS Code đóng. Slot có thể vẫn cần giữ khi runner chết và supervisor còn chạy job.
- **Phương án cân nhắc** Tiến trình VS Code quản hàng chờ sẽ phụ thuộc vòng đời cửa sổ. Giữ slot suốt lượt sẽ chiếm chỗ trong khi chạy gate hoặc chờ người duyệt. Giải phóng slot theo PID hoặc thời hạn có thể mở thêm phiên khi job cũ còn hoạt động. Gate và chờ duyệt dùng checkpoint riêng. Hàng chờ trước khi kích hoạt có vòng đời riêng. Sau khi kích hoạt, thời gian chờ phiên, gate và quyết định tiếp tục được ghi theo 003.

## 1.1. Hạ trần và quan sát tiến trình điều phối

- **Quyết định** Từ chối hạ `max_sessions` dưới số slot đang giữ trong cùng giao dịch kiểm tra và cập nhật cấu hình kho. Khi điều phối chưa sẵn sàng, tiếp tục cho lưu yêu cầu vào kho đã cấu hình. Extension đọc tín hiệu điều phối riêng để báo tình trạng và hướng dẫn trên host.
- **Lý do** Giao dịch chung với đường cấp slot giữ được trần ở mọi thời điểm và bảo toàn các phiên đã cấp. Trạng thái tiếp nhận cần phản ánh dữ kiện lưu bền vững, còn tín hiệu cấp kho giúp nhận biết điều phối dừng hoặc chưa qua bước đối chiếu.
- **Phương án cân nhắc** Trì hoãn áp dụng trần cần thêm cấu hình chờ và quy tắc hiển thị hai giá trị. Chặn tiếp nhận khi thiếu tín hiệu làm mất khả năng lưu yêu cầu trong lúc điều phối khởi động lại. Giữ tất cả lượt chờ trong tiến trình extension làm mất khả năng tự chạy khi cửa sổ đóng.

## 2. Mã lượt, worktree và quyền chạy thật

- **Quyết định** Runner chuẩn hóa tên thành slug ASCII chữ thường và cấp hậu tố số trong giao dịch ghi. Runner mở linked worktree theo mã tại commit cơ sở đã duyệt bằng `git worktree add --detach`, trong thư mục cha tin cậy dành riêng cho kho. Dữ liệu lưu thứ tự nhận, đường dẫn dự kiến và nguồn cấp quyền để đối chiếu sau gián đoạn. [Tài liệu Git worktree](https://git-scm.com/docs/git-worktree.html).
- **Lý do** Các bước đang dùng đường dẫn worktree và commit cơ sở. Worktree tách biệt giúp mỗi lượt giữ riêng đầu ra cùng tên và metadata Git. `TaskConfig.digest` hiện bao gồm đường dẫn worktree tuyệt đối, vì thế chữ ký pilot v1 ràng buộc worktree cố định. Luồng worktree do runner cấp dùng pilot v2 ký cấu hình tác vụ nguồn đầy đủ, hash hồ sơ và workflow, commit cơ sở và chính sách cấp đường dẫn. Cấu hình hiệu lực dẫn xuất chỉ thay worktree và được băm, lưu riêng. Runner kiểm tra lại pilot và cấu hình hiệu lực trước khi mở phiên hoặc phục hồi. Nếu quyền đã mất hoặc Git để lại trạng thái chưa xác minh, runner ghi bàn giao.
- **Phương án cân nhắc** Để extension tự đặt tên và chạy Git làm mất điểm đồng bộ chung. Thay worktree sau khi kiểm tra chữ ký v1 mở rộng quyền vượt nội dung đã ký. Dùng lại worktree nguồn khiến các lượt có thể ghi chung. Luồng CLI v1 giữ worktree cố định. Trên kho có điều phối, luồng này dùng chung giới hạn phiên và khóa độc quyền worktree.

## 3. Bản đọc tiến trình và lịch sử

- **Quyết định** Thêm `progress` phiên bản 1. Runner tổng hợp checkpoint, workflow, lịch sử, biên nhận, đích duyệt, hộp thư quyết định và bàn giao trong một giao dịch đọc. Mỗi lượt có số phiên bản quan sát tăng nguyên tử cùng mọi thay đổi hiện trên bản đọc. Extension dùng mã trạng thái từ runner và ánh xạ sang nhãn tiếng Việt. Cho phiên bản CLI cũ, extension đọc `status` và hiển thị mức độ chắc chắn tương ứng.
- **Lý do** `submit` hiện lưu yêu cầu vào `review_requests` mà không tăng `checkpoint.sequence`. Cần số phiên bản riêng để báo **Chờ áp dụng quyết định** và giữ nguyên khóa phiên bản mà runner dùng để chuyển checkpoint. Lịch sử `review_opened`, `review_decision` và `gate_intent` cho biết đích nào bị thu hồi. `input_kind=review_revision` nối bước duyệt với lần kiểm tra của bước sinh đầu ra. `attempts` cùng biên nhận supervisor cho biết lần thử nào thực sự đã mở.
- **Phương án cân nhắc** Ghép nhiều phản hồi CLI trong extension có thể trộn checkpoint và đích duyệt thuộc hai thời điểm. Suy ra kết quả từ nút vừa bấm dễ nhầm chữ ký đã nhận với quyết định đã áp dụng. Lấy lịch sử từ worktree hiện tại có thể trả nội dung khác snapshot đã lưu.

## 4. Điều hướng và phạm vi nền tảng

- **Quyết định** Mở rộng Tree View hiện hữu và dùng `workspaceState` lưu danh sách gần đây cùng lượt được chọn. Dùng thao tác đọc một lần khi đổi lượt, sau đó kiểm tra mỗi 2 giây khi bảng mở. Giới hạn mỗi lần đọc tiến trình ở 2 giây để dành thời gian cho lần kiểm tra và kết xuất kế tiếp. Chặn phản hồi theo ngữ cảnh, thế hệ lựa chọn và phiên bản bản đọc.
- **Lý do** Extension 004 đã dùng `TreeDataProvider`, `execFile` và Workspace Trust. Bổ sung vào các điểm tích hợp hiện có giữ cùng cách thiết lập, thao tác ký và chẩn đoán. Baseline hỗ trợ mẫu Windows, còn CLI chỉ đăng ký hồ sơ thật `codex-linux`. Ca chạy thật dùng host đã đạt kiểm tra của 003/004, bao gồm hồ sơ Windows nếu đã được đăng ký và nghiệm thu.
- **Phương án cân nhắc** Webview đòi hỏi luồng điều hướng mới. Chuyển việc polling sang hàng chờ của runner chỉ cần thiết cho khởi chạy và phục hồi. Extension có thể đọc trực tiếp trạng thái qua CLI hiện có mà không thêm dịch vụ mạng.
