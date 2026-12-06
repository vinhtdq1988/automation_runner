# Kế hoạch triển khai 006 – Quản lý đặc tả và vòng lặp thực thi

**Nhánh Git** `master` · **Feature Spec Kit** `006-wsx-loop-management` · **Ngày** 2026-12-06 · [Đặc tả 006](spec.md)

## Tóm tắt

Mở rộng bảng wsx trong VS Code Desktop để quản lý mục spec và tác vụ, lưu kế hoạch thực thi trước khi chạy, theo dõi quyết định của runner và điều khiển từng lượt. CLI tiếp tục là giao diện giữa extension và runner. Runner lưu danh mục, bản kế hoạch đã xác nhận, yêu cầu điều khiển và mốc phục hồi trong cùng kho SQLite. Adapter Spec Kit cung cấp thứ tự bước, đầu ra và gate cho cả bản xem trước lẫn lượt chạy.

## Bối cảnh kỹ thuật

| Hạng mục | Thiết kế |
| --- | --- |
| Ngôn ngữ và môi trường | Python ≥ 3.12 cho CLI, runner và fixture. TypeScript, Node ≥ 20 và VS Code Desktop ≥ 1.95 cho extension. Chế độ thật dùng hồ sơ host Linux đã được phê duyệt theo 003–005. |
| Phụ thuộc | Dùng SQLite, PyYAML, Git, OpenSSH và API VS Code hiện có. Sơ đồ dùng HTML/CSS của webview với nhãn chữ và điều hướng bằng bàn phím. |
| Lưu trữ | Kho mới dùng schema SQLite 2. Kho 0/1 nâng cấp theo giao dịch bằng `migrate-state --legacy-writers-stopped` sau khi đối chiếu worker và slot. Dùng snapshot và kho bằng chứng hiện có. Tiến trình và thao tác điều khiển đi qua CLI. |
| Kiểm thử | Chạy các bộ `pytest`, `npm run check`, `npm test` và `npm run test:host` hiện có để kiểm tra hồi quy. Dùng fixture và VS Code Desktop để nghiệm thu từng kịch bản và thao tác từ hai cửa sổ theo [quickstart](quickstart.md). |
| Mục tiêu | 4/5 người chọn đúng mục trùng tên trong 30 giây. Từ lúc runner chấp nhận dừng đến lúc chấp nhận tiếp tục có 0 phiên mới và 0 lần chuyển bước của lượt đó. |
| Phạm vi | Mỗi lần chạy chọn một tác vụ và một bản kế hoạch. Mỗi lệnh điều khiển chọn đúng một lượt. Hàng chờ và quyền pilot dùng chung cơ chế 005. |

## Kiểm tra hiến chương

| Điều khoản | Trước nghiên cứu | Sau thiết kế |
| --- | --- | --- |
| I. Runner điều phối workflow | Giữ quyền quyết định trong runner. | Đạt. Extension hiển thị lịch sử và gửi yêu cầu. Runner xác nhận dừng, quyết định tiếp tục, đánh giá gate và lưu nhánh thử lại hoặc bàn giao. |
| II. Tích hợp qua adapter | Tái sử dụng adapter Spec Kit. | Đạt. Kế hoạch lấy bước, đầu ra và phiên bản gate từ adapter. Adapter ánh xạ đầu vào spec có sẵn vào bước `specify`. |
| III. Tiếp tục từ trạng thái đã lưu | Dùng checkpoint và bằng chứng hiện có. | Đạt. Yêu cầu, mốc dừng và ranh giới tính giờ được lưu. Khi phục hồi, runner đối chiếu phiên, gate và bản duyệt trước khi thực thi. |
| IV. Kiểm soát thực thi | Kế thừa giới hạn, quyền tối thiểu và gate ngoài worktree. | Đạt. Runner kiểm tra quyền và ngân sách khi nhận, cấp worktree, tiếp tục và mở phiên. Cơ chế dừng dùng biên nhận đã xác minh. |
| V. Tiếng Việt | Viết tài liệu theo quy tắc repo. | Đạt. Giữ tên bước, schema và định danh kỹ thuật trong hợp đồng. |
| Ràng buộc vận hành | Giữ cơ chế quản lý phiên, worktree và duyệt của 003–005. | Đạt. `max_sessions` và worktree riêng tiếp tục áp dụng. Giữ cách từ chối tác vụ có `depends_on` của 003 vì 006 chưa hỗ trợ chạy theo quan hệ phụ thuộc. Merge, deploy và xóa cần người phụ trách phê duyệt. |

## Cấu trúc dự án

```text
src/wsx/
├── adapters/speckit.py     # Ánh xạ bước và đầu vào Spec Kit
├── catalog.py              # Dự kiến thêm, xử lý danh mục và kế hoạch thực thi
├── cli.py                  # Hợp đồng CLI và kiểm tra ngữ cảnh
├── state.py                # Giao dịch và mốc đã lưu
├── run_lock.py             # Khóa ngắn tại ranh giới tiếp nhận dừng
├── runner.py               # Quyết định chạy, dừng và tiếp tục
├── scheduler.py            # Hàng chờ, cấp slot và phục hồi điều phối
├── supervisor.py           # Hợp đồng và biên nhận supervisor
├── codex_supervisor.py     # Ranh giới monitor mở phiên thật
├── recovery.py             # Đối chiếu phiên, gate và bằng chứng
├── limits.py               # Hạch toán thời gian, chi phí và số lần thử
├── progress.py             # Tiến trình và lịch sử có thể truy vết
└── gates/documents.py      # Kiểm chứng đầu ra và đầu vào đã duyệt
extensions/vscode-wsx/
├── src/                    # Bảng danh mục, kế hoạch, sơ đồ và hồ sơ lượt
└── tests/                  # Hợp đồng và VS Code host
tests/
├── fixtures/wsx_demo.py
└── integration/
specs/006-wsx-loop-management/
├── plan.md
├── research.md
├── data-model.md
├── contracts/loop-management.md
└── quickstart.md
```

## Thiết kế theo giai đoạn

### Phạm vi nghiệm thu

| Yêu cầu | Luồng nghiệm thu |
| --- | --- |
| FR-001, FR-002 | Danh mục và lịch sử qua SC-001. |
| FR-003, FR-004 | Xác nhận đúng kế hoạch, bảo vệ đích và duyệt snapshot qua SC-002 và SC-003. |
| FR-005, FR-006 | Sơ đồ từ sự kiện runner, nhánh thử lại và bàn giao qua SC-003. |
| FR-007, FR-010 | Hàng chờ, ngữ cảnh, đối chiếu yêu cầu và dữ liệu cũ qua SC-005. |
| FR-008, FR-009 | Mốc dừng và tiếp tục cùng mã lượt, giới hạn, duyệt và slot qua SC-004 và SC-005. |
| FR-011 | Giữ ba khung của extension và kiểm tra thiết lập lại workspace, vận hành và mở lịch sử theo SC-006. |

### Giai đoạn 0 – Nghiên cứu

Chốt danh tính theo kho, cách xác nhận kế hoạch, nguồn spec, ranh giới ghi trước khi dừng và cách bảo toàn lịch sử 005. [Quyết định nghiên cứu](research.md)

### Giai đoạn 1 – Thiết kế và hợp đồng

1. Danh mục và kế hoạch dùng giao dịch chung với tiếp nhận lượt. Liên kết lịch sử có tính truy vết theo mã gốc. Hash đầu vào khóa phiên bản kế hoạch, kể cả khi cùng một mã mục được đổi liên kết.
2. Với spec có sẵn, runner lưu biên nhận nhập riêng, áp dụng gate đặc tả và đưa đúng bản đến `review-spec`. Runner hiển thị nguồn và đích, công bố tệp mới bằng thao tác nguyên tử có điều kiện đích trống và thay bản sửa thuộc lượt dưới khóa công bố cùng quyền ghi riêng. Sau gián đoạn, nhật ký giúp xác minh từng tệp đã ghi và phần còn lại. Gate và đích duyệt chỉ mở khi cả nhóm đã được xác minh. Xung đột dẫn tới cấu hình có đích mới và kế hoạch mới được xác nhận. Bước lập kế hoạch phát triển chỉ dùng nguồn đã duyệt.
3. Runner lưu yêu cầu dừng trước khi đối chiếu công việc đang diễn ra. Giao dịch điều khiển và khóa ngắn theo lượt chặn cấp phiên, mở gate, chuyển bước và áp dụng quyết định duyệt. Runner tăng phiên bản quan sát trong cùng giao dịch ghi thay đổi điều khiển hoặc tiến trình. Trong lúc đối chiếu, tiếp tục trả `stop_in_progress`. Chạm trần khi còn thiếu bằng chứng dẫn tới bàn giao và giữ slot chưa xác minh. Tiếp tục từ checkpoint đã xác nhận sau khi đánh giá quyền, giới hạn, điều kiện duyệt và slot hiện có.
4. Extension giữ **Cài đặt**, **Vận hành** và **Lịch sử vận hành** thành ba khung. Danh mục và sơ đồ thuộc **Vận hành**. Mở tiến trình theo khóa ngữ cảnh và mã lượt. Sơ đồ dùng bản xem trước từ adapter và các sự kiện đã lưu, gồm biên nhận phiên, gate, quyết định và bằng chứng.
5. Trước khi nghiệm thu SC-001 đến SC-006, chạy kiểm thử tích hợp về dừng gần thời điểm hoàn tất hoặc duyệt, chạm trần khi đang dừng, yêu cầu dựa trên bản đọc cũ, xung đột tại ranh giới ghi và phục hồi công bố dở dang. Nghiệm thu gồm nâng cấp từ schema 0 và 1, kiểm tra CLI v1/v2 và ca host thật theo điều kiện phê duyệt hiện hành.

[Mô hình dữ liệu](data-model.md) · [Hợp đồng CLI và bảng wsx](contracts/loop-management.md) · [Hướng dẫn nghiệm thu](quickstart.md)
