# Checklist chất lượng đặc tả 006

**Mục đích** Rà soát đặc tả trước khi lập kế hoạch  
**Ngày** 2026-12-06  
**Tài liệu** [Đặc tả 006](../spec.md)

## Chất lượng nội dung

- [x] Yêu cầu mô tả hành vi quan sát được và dành chi tiết triển khai cho kế hoạch.
- [x] Nội dung nêu việc người vận hành và người phụ trách cần làm.
- [x] Thuật ngữ về spec, gate, worktree và hai loại kế hoạch được giải thích trong ngữ cảnh sử dụng.
- [x] Có đủ kịch bản, trường hợp biên, yêu cầu, dữ liệu chính, tiêu chí thành công và giả định.

## Mức độ đầy đủ

- [x] Các quyết định cần thiết đã được ghi nhận trong yêu cầu và giả định.
- [x] Yêu cầu có hành vi và điều kiện kiểm tra cụ thể.
- [x] Tiêu chí thành công có số ca, ngưỡng thời gian hoặc kết quả đo được.
- [x] Tiêu chí có thể kiểm tra bằng thao tác và kết quả quan sát được.
- [x] Mỗi kịch bản có điều kiện, thao tác và kết quả cần nghiệm thu.
- [x] Trường hợp biên bao phủ mất kết nối, đổi đầu vào, các yêu cầu đồng thời và thiếu bằng chứng.
- [x] Phạm vi quy định mức quản lý danh sách, loại vòng lặp và đích của từng thao tác điều khiển.
- [x] Phụ thuộc và giả định được đối chiếu với Loop Engineering, hiến chương và đặc tả 003–005.

## Mức độ sẵn sàng

- [x] `FR-001`–`FR-002` được kiểm tra qua kịch bản quản lý danh sách, `SC-001` và ca lượt cũ trong `SC-005`.
- [x] `FR-003`–`FR-006` được kiểm tra qua kịch bản lập kế hoạch, theo dõi vòng lặp, `SC-002` và `SC-003`.
- [x] `FR-007`–`FR-010` được kiểm tra qua kịch bản điều khiển lượt, các trường hợp biên, `SC-004` và `SC-005`.
- [x] `FR-011` có ca nghiệm thu `SC-006` cho kết nối lưu theo workspace, khung vận hành và lịch sử truy cập được khi đang theo dõi lượt.
- [x] Cách lưu dữ liệu, điều phối yêu cầu và dựng sơ đồ thuộc giai đoạn lập kế hoạch.

## Ghi chú

- Dấu kiểm ghi kết quả rà soát tài liệu. Các ca trong tiêu chí thành công dành cho nghiệm thu tính năng sau triển khai.
- Rà soát sau phân tích đã đối chiếu thao tác đổi tên ở SC-001, chính sách chọn đích mới và hai thời điểm phát sinh xung đột ở SC-002, cùng yêu cầu điều khiển dựa trên bản đọc cũ ở SC-005. Các ca kiểm thử tích hợp về dừng, phục hồi và bảo vệ đích có task riêng trước nghiệm thu trong [danh sách công việc](../tasks.md).
- Đợt rà soát trước phản biện bổ sung ranh giới ghi nguyên tử, công bố nhóm dở dang, cấu hình đích thay thế, tiếp tục trong lúc đang dừng, chạm trần khi chưa đủ bằng chứng và nâng cấp có xác nhận từ schema 0/1. Hợp đồng ghi rõ dạng dữ liệu CLI và tương thích v1. Các ca này chờ thực hiện trong T003, T025, T037 và T040. [Hợp đồng CLI](../contracts/loop-management.md) · [Hướng dẫn nghiệm thu](../quickstart.md)
