# Công việc triển khai 004 – Extension cài đặt và vận hành wsx

## Tiền đề môi trường

Trước khi giao danh sách này cho runner, hoàn tất hồ sơ thực thi thật trên Windows theo [kế hoạch](plan.md). Nhật ký ghi kết quả chuẩn bị và kiểm thử CLI 003. [Nhật ký](implementation-log.md)

## Giai đoạn 1 – Chuẩn bị gói

- [X] T001 Khai báo gói extension, lệnh build, check, test và đóng gói cho FR-009 trong `extensions/vscode-wsx/package.json`.

## Giai đoạn 2 – Cài đặt và chạy mẫu

**Nghiệm thu độc lập** Cài VSIX trên hồ sơ VS Code sạch, phát hiện điều kiện thiếu và mở được lượt mẫu.

- [X] T002 [US1] Đăng ký bảng wsx, lệnh kết nối và Workspace Trust cho FR-001, FR-007 trong `extensions/vscode-wsx/src/extension.ts` và `extensions/vscode-wsx/package.json`.
- [X] T003 [US1] Kiểm tra điều kiện, xác nhận nguồn cài, chọn bản có sẵn và chạy fixture cho FR-001, FR-002. Áp dụng các trường host, workspace, CLI, state-dir, nguồn và chế độ của thực thể Kết nối trong [mô hình dữ liệu](data-model.md) tại `extensions/vscode-wsx/src/setup.ts`.

## Giai đoạn 3 – Khởi chạy, theo dõi và tiếp tục

**Nghiệm thu độc lập** Theo dõi lượt từ hai cửa sổ, mở lại sau khi tải lại cửa sổ và tiếp tục đúng lượt sau gián đoạn.

- [X] T004 [US2] Tích hợp `start`, `status` và `resume` qua mảng đối số cho FR-003, FR-005, FR-008. Lưu host, state-dir và run-id của Tham chiếu lượt trước khi mở tiến trình trong `extensions/vscode-wsx/src/runs.ts`. [Mô hình dữ liệu](data-model.md)
- [X] T005 [US2] Hiển thị checkpoint sequence, bước, ngân sách, thời điểm đọc, lỗi và bàn giao theo thực thể Trạng thái quan sát cho FR-004 trong `extensions/vscode-wsx/src/runs.ts`. [Mô hình dữ liệu](data-model.md)

## Giai đoạn 4 – Xem và duyệt đầu ra

**Nghiệm thu độc lập** Xem đúng snapshot, gửi hai quyết định ký và xử lý đích hết hiệu lực.

- [X] T006 [US3] Thêm `review-snapshot` cho FR-006 trong `src/wsx/cli.py`, mở trạng thái chỉ đọc qua `src/wsx/state.py`, xác minh dữ liệu qua `src/wsx/snapshots.py` và kiểm tra tệp bị sửa, đích cũ và giới hạn kích thước trong `tests/integration/test_review_snapshot.py`.
- [X] T007 [US3] Tích hợp run-id, target-id, version digest, manifest và thao tác được phép của Phiên bản duyệt cho FR-006, FR-007. Lưu request-id, action, đường dẫn yêu cầu và chữ ký theo thực thể Yêu cầu ký trong `extensions/vscode-wsx/src/reviews.ts`. [Mô hình dữ liệu](data-model.md)

## Giai đoạn 5 – Đóng gói và nghiệm thu

- [X] T008 Chạy kiểm thử TypeScript và Extension Host cho SC-002, SC-003, SC-004 trong `extensions/vscode-wsx/tests`.
- [X] T009 Đóng gói VSIX và kiểm tra luồng trên hồ sơ Windows sạch cho SC-001, SC-005. Cập nhật hướng dẫn cài và khôi phục tại `README.md`.

## Phụ thuộc và thứ tự

Trong lượt triển khai, hoàn thành lần lượt luồng mẫu, theo dõi lượt và duyệt. T008–T009 xác minh toàn bộ. Phiên này theo dõi tuần tự trên một workspace.

```json
{
  "T001": [],
  "T002": ["T001"],
  "T003": ["T002"],
  "T004": ["T003"],
  "T005": ["T004"],
  "T006": ["T005"],
  "T007": ["T006"],
  "T008": ["T007"],
  "T009": ["T008"]
}
```
