import os
import glob

def check_real_context():
    # 1. Trỏ vào file bối cảnh lịch sử
    path = os.path.expanduser("~/.gemini/antigravity/conversations/*.pb")
    files = glob.glob(path)
    if not files: 
        print("Mất tệp dữ liệu!")
        return
        
    latest_file = max(files, key=os.path.getmtime)
    
    with open(latest_file, "rb") as f:
        content = f.read()

    try:
        # Bóp nát cục file binary ra dạng Text (Phớt lờ mọi mã lỗi mỡ màng)
        decoded = content.decode('utf-8', errors='ignore')
        
        # CHIẾN THUẬT SIÊU ĐẲNG CỦA AI: 
        # Cắt chuỗi theo khoảng trắng. Mã Base64 của cục hình ảnh 1MB thường là 
        # mảng vạn ký tự dính sát nhịt đéo bao giờ có Space.
        # Filter thẳng tay vứt sọt rác toàn bộ các chuỗi >100 ký tự không khoảng trắng.
        words = decoded.split()
        real_text_words = [w for w in words if len(w) < 100]
        
        # Bây giờ mảng `real_text_words` 100% chỉ còn chứa 
        # code python, text Việt Nam, text tiếng Anh thuần túy cữ ngắn.
        # Tỉ lệ quy đổi khắt khe nhất: 1 từ = 1.3 đến 1.5 token. Tao cứ lấy max 1.5 cho an toàn.
        est_tokens = int(len(real_text_words) * 1.5)
        
        # Thêm 500 token bù cho thông số Vision của 2 tấm ảnh.
        est_tokens += 500 
        
        # Ép về chuẩn K Token
        est_k = est_tokens / 1000
        
        print(f"🧠 {est_k:.1f}k/1M")
        
    except Exception as e:
        print("Lỗi bóc tách:", e)

if __name__ == "__main__":
    check_real_context()
