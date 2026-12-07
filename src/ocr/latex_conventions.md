# Quy ước LaTeX cho OCR Giải tích 1

## Quy ước (đưa vào prompt)
- [ĐÃ DUYỆT] Phân số viết hai tầng trên giấy thì dùng `\frac{a}{b}` (không dùng `\dfrac`). Phân số người viết viết một dòng bằng dấu gạch chéo thì giữ nguyên `a/b`.
- [ĐÃ DUYỆT] Tên hàm luôn có dấu gạch chéo ngược: các hàm lượng giác, logarit, hàm mũ và `\lim` (ví dụ `\sin`, `\ln`, `\exp`, `\lim`); không viết `sin`, `ln` trần.
- [ĐÃ DUYỆT] Đối số của hàm: chép đúng ngoặc người viết dùng. Viết `\sin x` nếu người viết không có ngoặc, viết `\sin(x)` nếu có ngoặc; không tự thêm hay bỏ ngoặc.
- [ĐÃ DUYỆT] Giới hạn viết dạng `\lim_{x \to a}`; giới hạn một phía viết `a^{+}`, `a^{-}`.
- [ĐÃ DUYỆT] Vô cùng: chép đúng dấu người viết ghi (`\infty`, `+\infty` hoặc `-\infty`); không tự thêm dấu `+`.
- [ĐÃ DUYỆT] Vi phân viết `dx`, `dt`, `du`, `dv`; không dùng `\mathrm{d}`.
- [ĐÃ DUYỆT] Cận tích phân và thế cận: chép đúng vị trí trên/dưới người viết đặt, kể cả khi trông bất thường (không tự đảo cho hợp lý). Thế cận chép đúng ký hiệu và ngoặc người viết dùng: ngoặc vuông thì `[F(x)]_{a}^{b}`, gạch đứng thì `|_{a}^{b}`; không tự thêm hay bỏ ngoặc, không đổi từ dạng này sang dạng kia.
- [ĐÃ DUYỆT] Phép nhân: chép đúng. Người viết có dấu chấm nhân thì dùng `\cdot` (ví dụ `a \cdot b`); viết liền thì viết liền (ví dụ `ab`). Không tự thêm hay bỏ dấu nhân.
- [ĐÃ DUYỆT] Dùng `\Rightarrow` cho dấu suy ra nằm GIỮA hai biểu thức trên cùng một dòng, và `\sim` cho vô cùng bé tương đương.
- [ĐÃ DUYỆT] Ký hiệu đầu dòng không phải biểu thức (`+)`, `-)`, `a)`) và mũi tên suy ra đứng ở ĐẦU dòng (`⇒`, `=>`): ghi vào `text` (mũi tên viết là `=>`), KHÔNG ghi vào `latex`. Dấu `-` đầu dòng đứng liền trước một biểu thức là dấu trừ: giữ trong `latex`. Dấu `=` đầu dòng (kể cả khi viết `(=)`) là một phần biểu thức: giữ `=` ở đầu `latex`, không tự thêm vế trái. Khi dòng có dạng `<chữ tiếng Việt> = <giá trị>` (bên trái dấu `=` không có ký hiệu toán học), `latex` chỉ chứa `<giá trị>`, không đặt `=` ở đầu `latex`.
- [ĐÃ DUYỆT] Chữ tiếng Việt ở đầu dòng (kể cả viết tắt) vào `text`. Không đưa vào `latex`, kể cả bọc trong `\text{...}`. Dấu câu giữa các biểu thức (`;`, `,`) viết thẳng, không bọc `\text{}`. Chỉ dùng `\text{...}` khi chữ nằm GIỮA một biểu thức và không thể tách.
- [ĐÃ DUYỆT] Mọi công thức nằm sau chữ trên cùng dòng, kể cả rất ngắn (`\frac{0}{0}`, `1^{\infty}`), phải vào `latex`, không để lại trong `text`.
- [ĐÃ DUYỆT] Chuẩn hóa chữ viết tắt/teencode tiếng Việt ở `text` sang tiếng Việt đầy đủ theo ngữ cảnh, không bịa thêm ý.
- [ĐÃ DUYỆT] Mỗi dòng trên giấy là một bước. Chuỗi nhiều dấu `=` nằm trên cùng một dòng thì giữ nguyên trong một bước.
- [ĐÃ DUYỆT] `final_answer_latex` chỉ chứa giá trị hoặc biểu thức kết quả (phần bên phải dấu `=` cuối cùng của dòng kết luận), không kèm vế trái hay tiền tố như `f'(x) =`, `\lim ... =`, `\int ... =`.
- [ĐÃ DUYỆT] Được dùng ngữ cảnh toán để đọc ký tự mơ hồ (ví dụ `\ln` thay vì `In`, `t` thay vì `+`), nhưng không dùng để sửa nội dung toán của người viết và không thêm bước còn thiếu.
- [HOÃN] Dùng `\left(...\right)` và `\left[...\right]` cho ngoặc bao quanh biểu thức cao. (Chuẩn hóa khi chấm đã bỏ `\left`/`\right`; chỉ đưa vào prompt nếu baseline cho thấy lỗi tương ứng.)
- [HOÃN] Dùng ngoặc nhọn cho mọi chỉ số và số mũ, kể cả một ký tự. (Chuẩn hóa khi chấm đã xử lý.)
- [HOÃN] Viết cận tích phân xác định dạng `\int_{a}^{b}` với cận trong ngoặc nhọn. (Chuẩn hóa khi chấm đã xử lý.)

## Chuẩn hóa bổ sung (dùng khi chấm)
- [ĐÃ DUYỆT] Quy đổi `\dfrac` và `\tfrac` về `\frac`.
- [ĐÃ DUYỆT] Bỏ `\displaystyle`, `\limits`, `\nolimits`.
- [ĐÃ DUYỆT] Bỏ ngoặc nhọn quanh đúng 1 ký tự hoặc đúng 1 lệnh LaTeX trong chỉ số và số mũ: `a^{2}` thành `a^2`, `x_{0}` thành `x_0`, `^{\infty}` thành `^\infty`. Ngoặc quanh nhiều ký tự (ví dụ `^{-1}`) giữ nguyên.
- [ĐÃ DUYỆT] Bỏ `\left`, `\right` và các lệnh kích thước `\big`, `\Big`, `\bigg`, `\Bigg` (kể cả biến thể `l`/`r`). Ngoặc rỗng `\left.` và `\right.` bỏ hoàn toàn cả dấu chấm. Ví dụ `\left. F(x) \right|_{a}^{b}`, `\Big|_{a}^{b}` và `|_{a}^{b}` cùng về một dạng.
- [ĐÃ DUYỆT] Bỏ mọi khoảng trắng và các lệnh khoảng cách `\,`, `\;`, `\:`, `\!`, `\quad`, `\qquad`, `\ ` (gồm khoảng trắng quanh toán tử và sau dấu phẩy).
- [ĐÃ DUYỆT] Quy đổi `\mathrm{d}` thành `d` (ví dụ `\mathrm{d}x` thành `dx`) và `\mathrm{e}` thành `e`.
- [ĐÃ DUYỆT] Quy đổi `\rightarrow` thành `\to`.
- [ĐÃ DUYỆT] Quy đổi `\leq` thành `\le`, `\geq` thành `\ge`, `\neq` thành `\ne`.
- [ĐÃ DUYỆT] Quy đổi `\implies` và `\Longrightarrow` thành `\Rightarrow`.

## KHÔNG chuẩn hóa (tính là sai, vì khác cách chép)
- Dấu nhân `\cdot` so với viết liền (`a \cdot b` khác `ab`).
- Có ngoặc đối số so với không có (`\sin x` khác `\sin(x)`).
- Phân số hai tầng so với dấu gạch chéo (`\frac{a}{b}` khác `a/b`).
- Mọi biểu thức tương đương toán học nhưng viết khác (`\frac{x}{2}` khác `\frac{1}{2}x`).
- Dạng thế cận khác loại (`[F(x)]_{a}^{b}` khác `F(x)|_{a}^{b}`), vì ngoặc vuông và gạch đứng là hai ký hiệu khác nhau.