# Hợp đồng khái niệm giữa runner và adapter

Hợp đồng này mô tả điểm tích hợp với Spec Kit trong kiến trúc đề xuất. Một adapter mới cung cấp cùng các thông tin bên dưới để runner tiếp tục dùng cùng quy tắc điều phối. Cú pháp cấu hình, lệnh cụ thể, giao thức gọi và nơi lưu trạng thái sẽ được chọn khi thử nghiệm được duyệt.

| Trao đổi | Bên cung cấp | Thông tin và quy tắc |
| --- | --- | --- |
| Khai báo luồng | Adapter | Định danh kit và bước, thứ tự hoặc điều kiện chọn bước, vai trò thực hiện, cách gọi, đầu ra mong đợi, tham chiếu gate và tiêu chí xác nhận. |
| Khởi động bước | Runner qua cách gọi của adapter | Phạm vi tác vụ, mã lượt/bước/lần thử, ngữ cảnh tối thiểu, nơi ghi đầu ra và quyền cần thiết. Nếu mở phiên AI, phiên nhận đúng một bước cần suy luận. |
| Theo dõi và thu đầu ra | Kit hoặc phiên thực hiện | Định danh phiên hoặc job nếu có, trạng thái hoặc dấu hiệu tiến độ, kết quả hoặc mã thoát khi có, vị trí đầu ra và phạm vi. Runner chịu trách nhiệm chờ và phát hiện treo theo giới hạn. Khi nghi treo, runner ghi tín hiệu cùng mốc tiến độ cuối của đúng phiên hoặc job để quyết định chờ, thử lại an toàn hoặc bàn giao. |
| Kiểm tra kỹ thuật | Runner gọi gate do adapter tham chiếu | Gate nhận đầu ra đúng phạm vi và trả kết luận cùng bằng chứng. Script gate nằm ngoài worktree của tác vụ. Quyền của agent loại trừ thao tác sửa gate. Runner chỉ chuyển bước sau khi xác minh gate đạt và lưu trạng thái. |
| Duyệt và bàn giao | Người phụ trách và runner | Gate duyệt của kit có phạm vi riêng. Người phụ trách giữ quyền duyệt trước merge, deploy và xóa. Khi cần bàn giao, runner cung cấp trạng thái đã lưu, bằng chứng theo lượt và việc còn mở. |

Trạng thái mơ hồ được giữ là “chưa xác minh”. Runner dùng định danh lần thử, dấu vết phiên hoặc job và phạm vi đầu ra để quyết định chờ, phục hồi, chạy lại trong giới hạn hoặc bàn giao. Runner chạy gate sau khi mỗi phiên kết thúc. Khi gate trượt, runner chỉ lọc nhật ký lỗi và mở phiên mới cho cùng bước nếu lỗi chưa lặp y hệt và tác vụ vẫn còn trong mọi giới hạn. Nếu lỗi lặp y hệt hoặc tác vụ chạm bất kỳ giới hạn nào, runner dừng và bàn giao cho người phụ trách.

[Mô hình dữ liệu và chuyển trạng thái](../data-model.md) · [Hiến chương](../../../.specify/memory/constitution.md) · [Workflow SDD](../../../.specify/workflows/speckit/workflow.yml)
