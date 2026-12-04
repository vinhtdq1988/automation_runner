# Hướng dẫn nghiệm thu — Đối chiếu luồng Spec Kit

## Chuẩn bị

Sau khi có `report.md`, chạy các lệnh sau bằng PowerShell từ thư mục gốc workspace. Các lệnh mở nguồn đã lưu và báo cáo để rà soát. Các định danh và vị trí ban đầu của bốn phiên nằm trong mục “Cases from the Logs” của hồ sơ đánh giá. Dùng JSONL đã được phép đọc hoặc phần trích đã lưu nếu không có nguồn trực tiếp.

```powershell
$featurePath = 'specs/001-doi-chieu-spec-kit'
Get-Content -LiteralPath "$featurePath/spec.md" -Encoding UTF8
Get-Content -LiteralPath '.specify/assessments/phan-tich-idea-trong-idea-txt/research.md' -Encoding UTF8
Get-Content -LiteralPath '.specify/workflows/speckit/workflow.yml' -Encoding UTF8
Get-Content -LiteralPath "$featurePath/report.md" -Encoding UTF8
```

## Rà soát kết quả

| Kịch bản | Thao tác | Kết quả mong đợi |
| --- | --- | --- |
| Codex spec 009 | Mở từng mốc dừng, chờ, nhận kết quả và báo cáo cuối phiên được trích. Kiểm tra liên kết giữa yêu cầu kiểm tra, kết quả và spec/phase/task. Đối chiếu cơ chế Spec Kit được dẫn. | Dựng được từng lượt có bằng chứng, tách chờ và thu kết quả khỏi suy luận. Từng kiểm tra có kết quả theo phạm vi hoặc lý do chưa xác minh. Từng hoạt động chờ có trạng thái và căn cứ. |
| Claude T245–T246 | Mở mốc cuối phiên trước và mốc tiếp tục hay kết quả trong phiên sau. Kiểm tra định danh task cùng tiến độ hoặc kết quả làm căn cứ nối. Kiểm tra cơ chế tiếp tục và tình trạng bàn giao. | Xác định được việc còn mở, kiểm tra đang chạy hay đã có kết quả, thông tin mang sang, phần cần bổ sung và điều kiện tiếp tục hoặc bàn giao. Khả năng lặp thao tác có nguồn nếu được nêu. |
| Thiếu hoặc xung đột bằng chứng | Chọn một mốc thiếu bản ghi công cụ hoặc có tín hiệu lệch nhau, nếu có. Thử lần theo một báo cáo đạt chỉ có tóm tắt, hoặc một cơ chế chỉ có tài liệu mô tả. | Báo cáo nói rõ phần chưa xác minh và tài liệu cần bổ sung. Phạm vi mỗi kết quả được ghi đúng, các tín hiệu xung đột được dẫn riêng và độ áp dụng của cơ chế có căn cứ. |
| Số liệu và kết luận | Đối chiếu số lượt theo từng công cụ và khoảng thời gian theo đồng hồ với mốc nguồn. Kiểm tra mọi hoạt động trong hai dòng thời gian có dòng đối chiếu nếu đó là hoạt động chờ hoặc tiếp tục. Lần theo các dòng đối chiếu được dùng cho quyết định. | Có hai ca, đủ trạng thái đối chiếu, số liệu có phạm vi và các chỉ số thiếu dữ liệu được đánh dấu. Có một kết luận chung. Đề xuất thử wsx chỉ đạt khi có khoảng trống đã xác minh, một bước thử tuần tự, tín hiệu nghiệm thu và điểm duyệt của người có thẩm quyền. Kết luận dùng cơ chế sẵn có dẫn cơ chế đã được xác nhận. Kết luận cần thêm dữ liệu nêu đúng bằng chứng còn thiếu. |

Nghiệm thu khi cả hai ca có thể được rà soát độc lập và báo cáo đáp ứng FR-001 đến FR-007 cùng SC-001 đến SC-004. [Yêu cầu và tiêu chí thành công](spec.md#yêu-cầu) · [Mô hình báo cáo](data-model.md)
