# Hướng dẫn nghiệm thu tài liệu wsx

## Chuẩn bị

- Mở terminal tại thư mục gốc của repo. Cần PowerShell, trình đọc Markdown và quyền đọc tài liệu trong repo. Log gốc, nếu được cấp quyền đọc, dùng để kiểm tra sâu hơn theo mã nguồn trong báo cáo.
- Thực hiện các bước dưới đây sau khi `architecture.md` và `baseline.md` được soạn. Mở tệp và các liên kết trong trình đọc Markdown để kiểm tra ngữ cảnh của từng kết quả.

```powershell
$featureDocs = 'specs/002-wsx-architecture-baseline'
$deliverables = 'architecture.md', 'baseline.md' | ForEach-Object { Join-Path $featureDocs $_ }
$missing = @($deliverables | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) })
if ($missing.Count -gt 0) { throw ('Thiếu tài liệu cần nghiệm thu — ' + ($missing -join ', ')) }
$deliverables | ForEach-Object { Get-Content -LiteralPath $_ -Encoding UTF8 }
```

Lệnh phải đọc được cả hai tài liệu. Dùng các kịch bản sau để kiểm tra nội dung.

## 1. Rà soát năm tình huống điều phối

Trong `architecture.md`, bắt đầu ở bước vừa mở phiên AI. Với từng tình huống, ghi quyết định tiếp theo, vai trò chịu trách nhiệm và bằng chứng runner lưu hoặc bàn giao. [Chuyển trạng thái](data-model.md#chuyển-trạng-thái-dự-kiến) · [Hợp đồng adapter](contracts/runner-adapter.md)

| Tình huống | Kết quả mong đợi |
| --- | --- |
| Gate đạt | Runner lưu kết quả và chọn bước tiếp theo hoặc hoàn tất. |
| Gate trượt, lỗi chưa lặp y hệt và tác vụ còn trong mọi giới hạn | Runner lọc nhật ký lỗi và mở phiên AI mới cho cùng bước. |
| Gate trượt vì lỗi lặp y hệt trong khi tác vụ vẫn còn trong mọi giới hạn | Runner dừng và bàn giao bằng chứng cùng việc còn mở cho người phụ trách. |
| Chạm bất kỳ giới hạn nào | Runner dừng, ghi rõ giới hạn đã chạm và bàn giao. |
| Gián đoạn khi kết quả gate chưa rõ | Runner xác minh đúng lượt, lần thử và phạm vi đầu ra để quyết định dùng kết quả, chờ tiếp, chạy lại an toàn trong giới hạn hoặc bàn giao. |

Đạt SC-001 khi lần theo được 5/5 tình huống. Đồng thời kiểm tra adapter có cách gọi, đầu ra và gate, mỗi phiên AI xử lý một bước, agent có quyền tối thiểu và không sửa được gate ngoài worktree. Tìm điểm người phụ trách duyệt merge, deploy hoặc xóa, cùng các điều kiện `max_sessions`, worktree riêng và thứ tự đạt gate rồi merge của hướng mở rộng.

Kiểm tra thêm FR-002 với phiên có dấu hiệu treo khi tác vụ còn trong mọi giới hạn. Chỉ ra tín hiệu runner ghi, chẳng hạn mốc tiến độ cuối và trạng thái của đúng job. Lần theo ba quyết định và căn cứ tương ứng. Runner chờ nếu có dấu hiệu vẫn tiến triển hoặc chờ hợp lệ, thử lại nếu đã kiểm tra tình trạng lần trước và đủ điều kiện chạy lại an toàn, hoặc bàn giao nếu thiếu căn cứ để chờ hay thử lại an toàn. [Chuyển trạng thái](data-model.md#chuyển-trạng-thái-dự-kiến)

## 2. Đối chiếu hai ca baseline

1. Với Codex spec 009, lần theo C1 và C2 từ số liệu và trạng thái bàn giao đến đoạn nguồn tương ứng. So khớp từng cột đếm, đơn vị và mốc UTC. Kiểm tra riêng tín hiệu build thành công của C1, dừng vì giới hạn sử dụng và kết quả implement được tổng hợp ở C2. [Nguồn Codex](../001-doi-chieu-spec-kit/report.md#codex-spec-009--chờ-và-thu-kết-quả-kiểm-tra)
2. Với Claude T245–T246, kiểm tra `Read`, `Monitor` và `Bash` theo phạm vi từng đoạn. Kiểm tra việc gộp hai bản ghi cùng ID và ghi riêng lệnh chờ bị chặn. So khớp khoảng Phase 7, khoảng đến khi ghi kết quả của A2 và khoảng A1 → A2. Đối chiếu checkbox với phép đo SC-007 và việc nghiệm thu bằng người còn mở. [Nguồn Claude](../001-doi-chieu-spec-kit/report.md#claude-t245t246--tiếp-tục-giữa-hai-phiên)
3. Từ dòng số liệu Claude về lệnh chờ bị chặn, lần đến AĐ8. Kiểm tra A2:289–290 xác nhận lệnh `Bash` ghép `sleep 45` với đọc đầu ra bị chặn, và A2:311–312 ghi `DONE` qua lượt đọc cuối của job `b74xve5jv`. Tìm hai cơ chế được gợi ý, gồm `Monitor` theo điều kiện quan sát được và thông báo hoàn tất lệnh nền. Chỉ ra dấu vết sự kiện gắn với job này và bản ghi thu kết quả qua sự kiện là bằng chứng còn thiếu. [Số liệu Claude](../001-doi-chieu-spec-kit/report.md#số-liệu-điều-phối-1) · [AĐ8](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động)
4. Xác nhận cả hai ca ghi rõ giới hạn của thời gian theo đồng hồ, lý do token điều phối và thời gian thao tác tay chưa đo được, và bằng chứng còn thiếu cho tự chờ hoặc tiếp tục đúng lượt. Kiểm tra trạng thái “chưa xác minh” khi một tín hiệu chỉ xác nhận phần hẹp hơn kết luận cần kiểm tra. [Quy tắc ghi phép đo và quan sát](data-model.md#ca-và-quan-sát-baseline)

Đạt SC-002 khi cả 2 ca có nguồn tra lại được, mọi số lượt và khoảng thời gian đều có đơn vị, phạm vi và căn cứ, mọi phép đo thiếu dữ liệu đều có trạng thái và lý do.

## 3. Truy điều kiện xem xét thử nghiệm

1. Chọn một hoạt động lặp được dẫn từ `architecture.md` sang `baseline.md`. Lần theo cơ chế Spec Kit đã đối chiếu và ghi nhận hoạt động được đáp ứng, còn thiếu hoặc chưa đủ bằng chứng. [Bảng đối chiếu](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động)
2. Chỉ ra một giới hạn của bằng chứng và dữ liệu cần bổ sung để xác định phần còn thiếu, nhằm nối kết quả hoặc bàn giao với đúng lượt. Kiểm tra người chịu trách nhiệm duyệt và phạm vi một kit tuần tự. Xác nhận các mục chạy song song, nhiều kit, phụ thuộc giữa tác vụ và dashboard nằm trong lộ trình sau thử nghiệm. [Quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md)

Đạt SC-003 khi trong một lượt rà soát, người phụ trách truy được ít nhất một hoạt động lặp, một giới hạn của bằng chứng và các điều kiện còn cần xác minh trước khi xem xét thử nghiệm.
