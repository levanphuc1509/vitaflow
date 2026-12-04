"""Bổ sung idempotent 100 món ăn mới vào backend/data/food_data.csv và tạo data/exercise_catalog.json.

Chạy lại nhiều lần không sinh bản ghi trùng (kiểm tra chuẩn hóa theo TenMon / exercise id).
"""
import csv
import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOOD_CSV = ROOT / "backend" / "data" / "food_data.csv"
EXERCISE_JSON = ROOT / "data" / "exercise_catalog.json"

# 100 món ăn Việt Nam đa dạng: (TenMon, Protein, Carb, Fat, TheLoai)
# Calo được tính chuẩn theo công thức dinh dưỡng: round(4*P + 4*C + 9*F)
NEW_FOODS = [
    # --- Bữa sáng (20 món) ---
    ("Bánh mì nguyên cám kẹp trứng luộc (1 phần)", 14, 32, 7, "Tinh bột"),
    ("Bánh mì đen bơ đậu phộng chuối (1 phần)", 10, 40, 11, "Tinh bột"),
    ("Yến mạch qua đêm sữa chua Hy Lạp (1 hũ)", 18, 38, 6, "Tinh bột"),
    ("Cháo yến mạch ức gà nấm hương (1 tô)", 24, 34, 4, "Món nước"),
    ("Cháo cá lóc rau đắng (1 tô)", 22, 36, 4, "Món nước"),
    ("Cháo đậu xanh thịt nạc (1 tô)", 16, 42, 4, "Món nước"),
    ("Bánh cuốn trứng chả lụa (1 đĩa)", 17, 46, 9, "Tinh bột"),
    ("Xôi đậu đen mè rang (1 gói ~140g)", 9, 48, 6, "Tinh bột"),
    ("Xôi gấc chả nạc (1 gói ~140g)", 12, 46, 7, "Tinh bột"),
    ("Khoai lang mật nướng (1 củ ~150g)", 2.5, 32, 0.3, "Tinh bột"),
    ("Bánh ướt thịt nạc giá trụng (1 đĩa)", 16, 48, 5, "Tinh bột"),
    ("Bún mọc sườn non ít mỡ (1 tô)", 24, 52, 8, "Món nước"),
    ("Bún cá rô đồng (1 tô)", 23, 50, 7, "Món nước"),
    ("Bún thang gà xé trứng (1 tô)", 26, 48, 8, "Món nước"),
    ("Miến gà ta măng khô (1 tô)", 22, 44, 5, "Món nước"),
    ("Miến lươn trộn (1 tô)", 24, 46, 9, "Món nước"),
    ("Phở cuốn thịt bò rau sống (4 cuốn)", 20, 36, 5, "Mặn"),
    ("Trứng chần bánh mì nguyên cám (1 phần)", 15, 28, 8, "Tinh bột"),
    ("Bánh hỏi thịt nạc luộc (1 phần)", 20, 44, 6, "Tinh bột"),
    ("Súp gà ngô non nấm tuyết (1 tô)", 18, 26, 4, "Món nước"),

    # --- Cơm / Bún / Món Việt chính (20 món) ---
    ("Cơm tấm sườn cốt lết bỏ mỡ (1 đĩa)", 30, 62, 12, "Mặn"),
    ("Cơm gạo lứt cá hồi áp chảo (1 phần)", 28, 42, 13, "Hải sản"),
    ("Cơm gạo lứt ức gà xé phay (1 phần)", 34, 40, 5, "Mặn"),
    ("Cơm gà Hội An ít da (1 đĩa)", 28, 58, 9, "Mặn"),
    ("Cơm chiên gạo lứt trứng tôm (1 đĩa)", 22, 50, 10, "Hải sản"),
    ("Bún gạo lứt thịt bò xào giá (1 tô)", 26, 48, 7, "Mặn"),
    ("Bún đậu hũ nướng rau thơm (1 tô)", 18, 50, 8, "Chay"),
    ("Bún cá lóc bông điên điển (1 tô)", 24, 48, 6, "Món nước"),
    ("Bún mắm nêm thịt luộc (1 tô)", 24, 54, 10, "Mặn"),
    ("Mì rau củ xào tôm cải thìa (1 đĩa)", 22, 46, 7, "Hải sản"),
    ("Nui gạo lứt nấu thịt bằm cà rốt (1 tô)", 20, 46, 6, "Món nước"),
    ("Hủ tiếu khô tôm thịt nạc (1 tô)", 24, 56, 8, "Món nước"),
    ("Bánh canh cua thịt nạc (1 tô)", 25, 52, 7, "Món nước"),
    ("Bánh canh cá lóc (1 tô)", 23, 50, 6, "Món nước"),
    ("Gỏi ngó sen tôm thịt (1 đĩa)", 18, 22, 6, "Hải sản"),
    ("Gỏi gà bắp cải rau răm (1 đĩa)", 26, 14, 7, "Mặn"),
    ("Gỏi bưởi tôm khô thịt nạc (1 đĩa)", 19, 20, 4, "Hải sản"),
    ("Bò bía cuốn rau củ trứng (4 cuốn)", 12, 30, 6, "Ăn vặt"),
    ("Cơm cuộn rong biển cá ngừ (6 khoanh)", 18, 38, 5, "Hải sản"),
    ("Bánh tráng cuốn thịt heo luộc (1 phần)", 24, 38, 9, "Mặn"),

    # --- Món mặn giàu đạm (20 món) ---
    ("Ức gà áp chảo tiêu chanh (120g)", 36, 1, 4, "Mặn"),
    ("Ức gà nướng mật ong tỏi (120g)", 34, 8, 4.5, "Mặn"),
    ("Ức gà xào bông cải nấm đông cô (1 phần)", 32, 10, 6, "Mặn"),
    ("Thăn bò áp chảo măng tây (120g)", 30, 5, 9, "Mặn"),
    ("Thịt bò xào cần tây cà chua (1 phần)", 26, 8, 8, "Mặn"),
    ("Thịt bò hầm củ cải cà rốt (1 phần)", 28, 14, 9, "Mặn"),
    ("Thăn heo áp chảo sả nghệ (120g)", 29, 3, 7, "Mặn"),
    ("Thịt nạc vai rang gừng (100g)", 26, 4, 9, "Mặn"),
    ("Chả ức gà hấp nấm mèo (100g)", 25, 5, 4, "Mặn"),
    ("Trứng hấp thịt bằm nấm hương (1 chén)", 18, 4, 9, "Mặn"),
    ("Trứng cuộn rau củ không dầu (2 quả)", 13, 4, 10, "Mặn"),
    ("Cá hồi áp chảo sốt chanh dây (120g)", 26, 6, 14, "Hải sản"),
    ("Cá diêu hồng hấp gừng hành (120g)", 24, 2, 4, "Hải sản"),
    ("Cá chẽm nướng giấy bạc (120g)", 25, 2, 5, "Hải sản"),
    ("Cá ngừ đại dương áp chảo (120g)", 30, 0, 3, "Hải sản"),
    ("Tôm sú hấp nước dừa (120g)", 26, 3, 1.5, "Hải sản"),
    ("Tôm xào đậu hà lan cà rốt (1 phần)", 22, 10, 5, "Hải sản"),
    ("Mực ống hấp gừng sả (120g)", 22, 3, 2, "Hải sản"),
    ("Đậu hũ non hấp trứng tôm (1 phần)", 18, 6, 7, "Hải sản"),
    ("Tempeh áp chảo nước tương gừng (100g)", 19, 9, 10, "Chay"),

    # --- Rau / Canh / Salad (20 món) ---
    ("Canh rong biển đậu hũ thịt nạc (1 chén)", 11, 5, 2.5, "Món nước"),
    ("Canh bầu nấu tôm tươi (1 chén)", 10, 6, 1.5, "Món nước"),
    ("Canh mướp đắng nhồi thịt nạc (1 chén)", 14, 7, 5, "Món nước"),
    ("Canh rau ngót thịt bằm (1 chén)", 9, 5, 2.5, "Món nước"),
    ("Canh cải bó xôi nấu tôm (1 chén)", 10, 4, 1.5, "Món nước"),
    ("Canh bí đỏ đậu phộng chay (1 chén)", 5, 16, 4, "Chay"),
    ("Canh nấm thập cẩm đậu hũ (1 chén)", 8, 7, 3, "Chay"),
    ("Canh tần ô cá thác lác (1 chén)", 12, 4, 2, "Món nước"),
    ("Canh mồng tơi cua đồng (1 chén)", 9, 5, 2, "Món nước"),
    ("Canh súp lơ cà rốt sườn non (1 chén)", 11, 8, 4, "Món nước"),
    ("Salad ức gà sốt mè rang ít béo (1 đĩa)", 26, 12, 7, "Mặn"),
    ("Salad cá ngừ bơ trứng luộc (1 đĩa)", 24, 10, 12, "Hải sản"),
    ("Salad tôm xoài xanh rau mầm (1 đĩa)", 20, 16, 4, "Hải sản"),
    ("Salad đậu gà dưa leo cà chua bi (1 đĩa)", 11, 24, 5, "Chay"),
    ("Cải thìa luộc chấm xì dầu tỏi (150g)", 2.5, 4, 0.5, "Rau củ"),
    ("Đậu bắp luộc (120g)", 2.5, 8, 0.3, "Rau củ"),
    ("Su su cà rốt luộc (150g)", 2, 10, 0.3, "Rau củ"),
    ("Măng tây áp chảo tỏi (120g)", 3, 5, 3, "Rau củ"),
    ("Bí ngồi áp chảo tiêu đen (150g)", 2, 6, 3, "Rau củ"),
    ("Rau lang luộc (150g)", 3.5, 7, 0.4, "Rau củ"),

    # --- Bữa phụ / Trái cây / Đồ uống lành mạnh (20 món) ---
    ("Sữa chua Hy Lạp không đường (100g)", 10, 4, 2, "Đồ uống"),
    ("Sữa chua không đường hạt chia (1 hũ)", 5, 8, 4, "Đồ uống"),
    ("Sữa hạnh nhân không đường (250ml)", 1.5, 2, 3, "Đồ uống"),
    ("Sữa đậu nành không đường (250ml)", 8, 4, 4, "Đồ uống"),
    ("Sinh tố chuối yến mạch sữa hạt (1 ly)", 7, 34, 4, "Đồ uống"),
    ("Sinh tố dâu tây sữa chua không đường (1 ly)", 6, 18, 2, "Đồ uống"),
    ("Nước ép cần tây táo xanh (250ml)", 1, 14, 0.2, "Đồ uống"),
    ("Nước ép ổi không đường (250ml)", 1.5, 18, 0.3, "Đồ uống"),
    ("Trà xanh không đường chanh tươi (300ml)", 0, 2, 0, "Đồ uống"),
    ("Whey protein pha nước lọc (1 muỗng 30g)", 24, 2, 1.5, "Đồ uống"),
    ("Bưởi da xanh (200g)", 1.5, 18, 0.2, "Trái cây"),
    ("Dâu tây tươi (150g)", 1, 11, 0.4, "Trái cây"),
    ("Kiwi xanh (1 quả ~80g)", 1, 12, 0.4, "Trái cây"),
    ("Lê tươi (1 quả ~160g)", 0.6, 24, 0.2, "Trái cây"),
    ("Mận hậu (150g)", 1, 17, 0.3, "Trái cây"),
    ("Dứa tươi (150g)", 0.8, 19, 0.2, "Trái cây"),
    ("Hạnh nhân rang mộc (20g)", 4.2, 4, 10, "Ăn vặt"),
    ("Óc chó tách vỏ (20g)", 3, 2.8, 13, "Ăn vặt"),
    ("Đậu nành lông Nhật luộc Edamame (100g)", 11, 9, 5, "Ăn vặt"),
    ("Bánh gạo lứt không đường (2 cái ~20g)", 1.6, 16, 0.6, "Ăn vặt"),
]

EXERCISES = {
    "version": 1,
    "disclaimer": "Danh mục bài tập tham khảo. Nếu có đau nhói khớp, chóng mặt hoặc bệnh lý nền, hãy dừng tập và hỏi ý kiến bác sĩ/HLV.",
    "home_bodyweight_cardio_mobility": [
        {"id": "bw_glute_bridge", "name": "Glute Bridge (Nâng hông)", "type": "strength", "focus": "lower_body",
         "equipment": ["thảm"], "sets": "3×15", "cue": "Siết cơ mông ở đỉnh, không ưỡn thắt lưng.",
         "knee_friendly": True, "back_friendly": True, "caution": "Tránh đẩy quá cao gây võng lưng dưới."},
        {"id": "bw_wall_sit", "name": "Wall Sit (Ngồi tựa tường)", "type": "strength", "focus": "lower_body",
         "equipment": ["không cần"], "sets": "3×30-45s", "cue": "Lưng áp sát tường, gối thẳng hàng mũi chân.",
         "knee_friendly": True, "back_friendly": True, "caution": "Nếu đau gối trước, giữ góc gối > 100°."},
        {"id": "bw_bodyweight_squat", "name": "Bodyweight Squat (Squat không tạ)", "type": "strength", "focus": "lower_body",
         "equipment": ["không cần"], "sets": "3×12-15", "cue": "Đẩy hông ra sau, giữ ngực mở, gót chân chạm sàn.",
         "knee_friendly": False, "back_friendly": True, "caution": "Tránh xuống quá sâu nếu đau khớp gối."},
        {"id": "bw_incline_pushup", "name": "Incline Push-up (Chống đẩy nghiêng)", "type": "strength", "focus": "upper_body",
         "equipment": ["ghế/bàn vững"], "sets": "3×10-12", "cue": "Khuỷu tay mở 45°, giữ thân thẳng từ đầu đến gót.",
         "knee_friendly": True, "back_friendly": True, "caution": "Dùng tay nắm nếu đau cổ tay."},
        {"id": "bw_dead_bug", "name": "Dead Bug (Ổn định Core)", "type": "strength", "focus": "core",
         "equipment": ["thảm"], "sets": "3×10/bên", "cue": "Ép nhẹ thắt lưng sát thảm, thở ra khi duỗi tay chân đối diện.",
         "knee_friendly": True, "back_friendly": True, "caution": "Rất an toàn cho người hay mỏi lưng dưới."},
        {"id": "bw_bird_dog", "name": "Bird-Dog (Cân bằng lưng & Core)", "type": "strength", "focus": "core",
         "equipment": ["thảm"], "sets": "3×10/bên", "cue": "Giữ hông cân bằng, không xoay chậu khi duỗi chân.",
         "knee_friendly": True, "back_friendly": True, "caution": "Lót khăn dưới gối nếu thấy cấn khớp gối."},
        {"id": "bw_forearm_plank", "name": "Forearm Plank (Plank khuỷu tay)", "type": "strength", "focus": "core",
         "equipment": ["thảm"], "sets": "3×30-45s", "cue": "Siết bụng và mông, mắt nhìn xuống thảm.",
         "knee_friendly": True, "back_friendly": True, "caution": "Dừng ngay khi lưng dưới bắt đầu võng."},
        {"id": "cardio_brisk_walk", "name": "Đi bộ nhanh Zone 2", "type": "cardio", "focus": "full_body",
         "equipment": ["giày thể thao"], "sets": "25-40 phút", "cue": "Nhịp thở đều, vẫn nói được câu ngắn (RPE 5-6/10).",
         "knee_friendly": True, "back_friendly": True, "caution": "Phù hợp cho người mới hoặc đang bảo vệ khớp gối."},
        {"id": "cardio_step_touch", "name": "Low-Impact Step Touch & Arm Swing", "type": "cardio", "focus": "full_body",
         "equipment": ["không cần"], "sets": "4×45s (nghỉ 15s)", "cue": "Bước ngang nhịp nhàng, không bật nhảy.",
         "knee_friendly": True, "back_friendly": True, "caution": "Thay thế an toàn cho Jumping Jacks."},
        {"id": "cardio_cycling_easy", "name": "Đạp xe nhịp đều (Low-Impact)", "type": "cardio", "focus": "lower_body",
         "equipment": ["xe đạp tập"], "sets": "20-35 phút", "cue": "Chỉnh yên ngang hông để gối không gập quá gắt.",
         "knee_friendly": True, "back_friendly": True, "caution": "Giữ kháng lực vừa phải nếu mới phục hồi gối."},
        {"id": "mob_cat_cow", "name": "Cat-Cow (Giãn linh hoạt cột sống)", "type": "mobility", "focus": "core",
         "equipment": ["thảm"], "sets": "2×10 nhịp", "cue": "Chuyển động chậm theo nhịp hít vào - thở ra.",
         "knee_friendly": True, "back_friendly": True, "caution": "Biên độ vừa phải, không ép đau lưng."},
        {"id": "mob_hip_flexor", "name": "Half-Kneeling Hip Flexor Stretch", "type": "mobility", "focus": "lower_body",
         "equipment": ["thảm"], "sets": "2×30s/bên", "cue": "Cuộn nhẹ xương chậu, đẩy hông tới trước nhẹ nhàng.",
         "knee_friendly": True, "back_friendly": True, "caution": "Đặt đệm mềm dưới đầu gối tiếp sàn."},
        {"id": "mob_thoracic_open", "name": "Open Book Thoracic Rotation", "type": "mobility", "focus": "upper_body",
         "equipment": ["thảm"], "sets": "2×8/bên", "cue": "Nằm nghiêng mở ngực, giữ gối cố định trên sàn.",
         "knee_friendly": True, "back_friendly": True, "caution": "Giúp giảm cứng vai gáy dân văn phòng."},
        {"id": "mob_foam_roll", "name": "Foam Rolling đùi ngoài & lưng trên", "type": "mobility", "focus": "full_body",
         "equipment": ["con lăn foam"], "sets": "8-10 phút", "cue": "Lăn chậm, dừng 20s ở điểm căng cơ.",
         "knee_friendly": True, "back_friendly": True, "caution": "Không lăn trực tiếp lên đốt sống thắt lưng hoặc khớp gối."},
    ],
    "gym_strength": [
        {"id": "gym_hip_thrust", "name": "Barbell / Smith Hip Thrust", "type": "strength", "focus": "lower_body",
         "equipment": ["tạ đòn", "ghế tập", "đệm hông"], "sets": "4×10-12", "cue": "Cằm thu nhẹ, đẩy qua gót chân, khóa mông ở đỉnh.",
         "knee_friendly": True, "back_friendly": True, "caution": "Không ngửa cổ hay ưỡn lưng dưới ở đỉnh động tác."},
        {"id": "gym_rdl_db", "name": "Dumbbell Romanian Deadlift (RDL)", "type": "strength", "focus": "lower_body",
         "equipment": ["tạ đơn"], "sets": "3×10-12", "cue": "Gập bản lề hông, tạ trượt sát đùi, lưng luôn trung lập.",
         "knee_friendly": True, "back_friendly": False, "caution": "Giảm tạ hoặc đổi sang Glute Bridge nếu đau lưng dưới."},
        {"id": "gym_leg_press", "name": "Seated Leg Press", "type": "strength", "focus": "lower_body",
         "equipment": ["máy Leg Press"], "sets": "3×12", "cue": "Không khóa thẳng khớp gối ở đỉnh, đặt bàn chân rộng bằng vai.",
         "knee_friendly": True, "back_friendly": True, "caution": "Giữ mông và thắt lưng áp sát ghế suốt động tác."},
        {"id": "gym_bulgarian_split", "name": "Bulgarian Split Squat (Tạ đơn)", "type": "strength", "focus": "lower_body",
         "equipment": ["tạ đơn", "ghế tập"], "sets": "3×10/chân", "cue": "Đổ nhẹ thân trên về trước để ưu tiên mông, kiểm soát gối.",
         "knee_friendly": False, "back_friendly": True, "caution": "Bỏ tạ hoặc đổi sang Step-up thấp nếu đau gối."},
        {"id": "gym_cable_kickback", "name": "Cable Glute Kickback", "type": "strength", "focus": "lower_body",
         "equipment": ["máy kéo cáp", "dây cổ chân"], "sets": "3×15/chân", "cue": "Đá chân ra sau có kiểm soát, không vung lưng.",
         "knee_friendly": True, "back_friendly": True, "caution": "Chọn mức tạ vừa để tránh gồng thắt lưng."},
        {"id": "gym_lat_pulldown", "name": "Lat Pulldown (Kéo xô máy)", "type": "strength", "focus": "upper_body",
         "equipment": ["máy kéo xô"], "sets": "3×12", "cue": "Hạ vai xuống trước khi kéo thanh về phía ngực trên.",
         "knee_friendly": True, "back_friendly": True, "caution": "Không kéo thanh ra sau cổ để bảo vệ khớp vai."},
        {"id": "gym_seated_row", "name": "Seated Cable Row (Chèo cáp ngồi)", "type": "strength", "focus": "upper_body",
         "equipment": ["máy kéo cáp"], "sets": "3×12", "cue": "Ép bả vai về sau, giữ thân ổn định không đung đưa.",
         "knee_friendly": True, "back_friendly": True, "caution": "Giữ ngực thẳng, tránh gù lưng dưới."},
        {"id": "gym_db_incline_press", "name": "Incline Dumbbell Chest Press", "type": "strength", "focus": "upper_body",
         "equipment": ["tạ đơn", "ghế dốc 30°"], "sets": "3×10-12", "cue": "Khuỷu tay góc 45° so với thân, hạ tạ có kiểm soát.",
         "knee_friendly": True, "back_friendly": True, "caution": "Giảm góc nghiêng hoặc biên độ nếu đau vai trước."},
        {"id": "gym_db_shoulder_press", "name": "Seated Dumbbell Shoulder Press", "type": "strength", "focus": "upper_body",
         "equipment": ["tạ đơn", "ghế tựa"], "sets": "3×10", "cue": "Đẩy thẳng lên trong mặt phẳng vai, không ưỡn lưng.",
         "knee_friendly": True, "back_friendly": True, "caution": "Tránh đẩy qua đầu nếu đang đau/viêm khớp vai."},
        {"id": "gym_face_pull", "name": "Cable Face Pull", "type": "strength", "focus": "upper_body",
         "equipment": ["máy kéo cáp", "dây thừng"], "sets": "3×15", "cue": "Kéo dây về ngang trán, xoay ngoài khớp vai.",
         "knee_friendly": True, "back_friendly": True, "caution": "Bài tập tốt để ổn định vai và cải thiện tư thế."},
        {"id": "gym_pallof_press", "name": "Cable Pallof Press (Chống xoay Core)", "type": "strength", "focus": "core",
         "equipment": ["máy kéo cáp"], "sets": "3×12/bên", "cue": "Đẩy tay thẳng trước ngực, giữ thân không bị kéo xoay.",
         "knee_friendly": True, "back_friendly": True, "caution": "Thay thế tuyệt vời cho gập bụng khi đau lưng dưới."},
        {"id": "gym_cable_crunch", "name": "Kneeling Cable Crunch", "type": "strength", "focus": "core",
         "equipment": ["máy kéo cáp", "dây thừng"], "sets": "3×12-15", "cue": "Cuộn thân bằng cơ bụng, giữ hông cố định.",
         "knee_friendly": False, "back_friendly": False, "caution": "Thay bằng Pallof Press hoặc Dead Bug nếu đau lưng/gối."},
    ],
}


def norm(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).strip().lower().split())


def update_foods() -> tuple[int, int, int]:
    rows = []
    seen = set()
    max_id = 0
    if FOOD_CSV.exists():
        with FOOD_CSV.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                rows.append(r)
                seen.add(norm(r["TenMon"]))
                try:
                    max_id = max(max_id, int(r["ID"]))
                except (ValueError, TypeError):
                    pass
    before = len(rows)
    added = 0
    for name, p, c, fat, cat in NEW_FOODS:
        if norm(name) in seen:
            continue
        max_id += 1
        calo = round(4 * p + 4 * c + 9 * fat)
        rows.append({
            "ID": str(max_id),
            "TenMon": name,
            "Calo": str(calo),
            "Protein": str(p),
            "Carb": str(c),
            "Fat": str(fat),
            "TheLoai": cat,
        })
        seen.add(norm(name))
        added += 1
    with FOOD_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["ID", "TenMon", "Calo", "Protein", "Carb", "Fat", "TheLoai"])
        w.writeheader()
        w.writerows(rows)
    return before, added, len(rows)


def update_exercises() -> int:
    EXERCISE_JSON.write_text(json.dumps(EXERCISES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(EXERCISES["home_bodyweight_cardio_mobility"]) + len(EXERCISES["gym_strength"])


if __name__ == "__main__":
    before, added, after = update_foods()
    ex_count = update_exercises()
    print(f"food_data.csv: {before} -> {after} (+{added})")
    print(f"exercise_catalog.json: {ex_count} exercises")
