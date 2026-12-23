# CLAUDE.md: 6 Eksen Robot Kol

UR tarzı, sıfırdan tasarlanan, 3D baskı robot kol. Mekanik CAD, kontrol elektroniği, firmware ve Windows HMI paralel ilerliyor.

> **Bu dosya projenin ana dokümanıdır**; her bilgi buraya yazılır. `README.md` yalnızca GitHub ana sayfası için kısa tanıtımdır, ayrıntı içermez.

## Kaldığımız yer (23 Aralık 2026)

**Bilek modülü v3.1 (J5 eğilme + J6 dönme, MG996R) firmware'e ve dijital ikize işlendi** (fw0.16 / HMI v1.13.0): kinematik 6 eksen (ileri kinematik, bilek sabitken 3R planlayıcılar, 6 eksen poz IK `ik_pose`), 3B ikizde bileğin gerçek parçaları J4/J5/J6 ile döner, gripper uç flanşında. Firmware yeni `esp32dev-6eksen` profilinde J5 (GPIO17) ve J6 (GPIO4, fw0.17) sürer; eski profiller değişmedi. Ayrıntı "Bilek modülü (J5, J6)" bölümünde. Kolun omuz yerleşimi ve dirsek halkası ortalaması Berke'nin kararıyla şimdilik değişmedi.

**Arayüz animasyonları (HMI v1.12.0 ve v1.15.0):** QFluentWidgets ve superqt eklendi; eklem çubukları akarak gider, basınca dalga, gripper açıklık halkası, firmware yüklemede akan çubuk, kayan anahtarlar (v1.12). v1.15'te 30 hareketli öğe daha (nabızlar, bildirimler, ilerleme halkaları, kamera geçişi, boş durum animasyonu, açılış ekranı) ve sarı-siyah şeritli, animasyonsuz yeni E-STOP ("Yapılanlar", 22 Aralık).

**Kontrol kartı PCB v0.4 çizildi (`electronics/robot-kart/`), üretilmedi:** STEP/DIR/EN, E-STOP ve servo pinleri fw0.17 ile aynı, E-STOP kartta. Firmware'e TMC2209 UART kodu eklenmeden karta yüklenmemeli.

**Pin değişikliği (fw0.17 / HMI v1.15.1):** E-STOP **GPIO4 → GPIO34** (yalnız giriş, iç pull-up yok: dış pull-up şart), J6 servosu **GPIO5 → GPIO4** (GPIO5 strapping pini açılışta servoyu seğirtebiliyordu). Kart v0.4 bu pinlerle çizildi.

**Fark analizindeki eksikler (E-STOP hariç) işlendi (23 Aralık):** v1.17.0 Olaylar süzgeci/CSV, yedekle/geri yükle, ayar bütünlüğü ve değişiklik günlüğü; v1.18.0 manuel modda uç ≤250 mm/s; v1.19.0 Operatör/Mühendis rolü (PIN); v1.20.0 kaldığı yerden devam ve I/O kartı (fw0.18 `IO`).

**Yazılım ve elektronik tasarımı hazır; hiçbir şey gerçek donanımda denenmedi.** Sürümler: HMI v1.20.0, firmware fw0.18, testler CI'da geçiyor. **Gripper gerçek parçaya göre ayarlandı** (MG90S, Arduino'da ölçülen 40° açık / 180° kapalı; firmware 175° kullanır). Nesneyi ezmeden tutar. Varsayılan derlemede kapalı, `esp32dev-gripper` profiliyle yüklenir (aşağıdaki "Gripper" bölümü). **J4 bilek servosu (MG996R, GPIO23, ±90°) eklendi** (fw0.12, aynı profil): Kontrol sayfasında Jog kartında J4 satırı, uç (TCP) `Montaj1.STEP`'ten 333.5 mm. **3B ikiz artık Berke'nin gerçek tasarımı** (v1.11.0): `Montaj1.STEP`'ten çıkarılan dört parça mesh'i, gripper sade model. v1.11.1'den beri yüzeyler pürüzsüz (üçgen izi yok) ve yeşil hedef önizlemesi de gerçek parçalarla çizilir. v1.11.5'ten beri ekran kartıyla (OpenGL) çizilir, akıcı; GL yoksa eski yazılımsal yol (`ROBOT_HMI_3D=software` ile zorlanır).

Yazılım tarafı yüklemeye hazır sayılıyor: firmware kodu ile arayüz kodu artık taklit üzerinden değil, **doğrudan birbirine bağlanarak** sınanıyor (aşağıda "Uçtan uca test").

- **Şu anki aşama:** Aşama 0 (ölçü ve MOCK) ve Aşama 2 (parça temini) paralel.
- **Kullanıcıdan beklenen:**
  1. Boyların gerçek kolda doğrulanması. Tüm boylar `Montaj1.STEP`'ten alındı (h1 162.8, l2 248.2, l3 333.5, yanal 40.9 mm); Kalibrasyon sihirbazıyla teyit edilmeli.
  2. 24 V kaynağın etiketinde "DC" yazdığının kontrolü.
  3. BOM'daki zorunlu parçaların alınması.
  4. "Tasarım bitti" onayı ve yeni STEP.
- **Claude'un sıradaki işi:** ölçüler gelince `robot_config.json` güncellemesi; parçalar gelince Aşama 2–3'te adım adım eşlik. Donanım beklenirken onaylanan dört kalem bitti (yörünge/kinematik, güvenlik/hata yönetimi, kayıt-analiz-dijital ikiz, doküman/kullanım kolaylığı); arayüz artık kendini GitHub yayınlarından günceller (v1.9.0: depo özel olduğu için Ayarlar > Güncellemeler'e salt-okur erişim anahtarı girilmeli; indirilen sürüm kapanışta kendiliğinden kurulur). Arayüz tasarım sistemi elden geçirildi (v1.8.0): token tabanlı tema, WCAG AA kontrast, tutarlı bileşenler, odak halkaları.
- **Ölçümler için hazır araç:** arayüzdeki **Kalibrasyon** sayfası (Ctrl+6) redüktör oranını, eklem limitlerini, `l3` ve yanal ofseti adım adım ölçtürür; `l3` ve ofseti doğrudan ayar dosyasına yazar, diğerlerini rapora. Pin kılavuzu ve ilk enerji sırası uygulama içinde **F1** ile açılır.
- **Verilen kararlar:** üç eksen de yalnızca 38.4:1 redüktör (14/45 ek dişli yok); servolar prototip 1 dışı; ESP32 LM2596'dan, servolar sonra XL4016'dan; ana sigorta 3 A gecikmeli; GitHub'da tek dal (`main`).

## Yapılanlar

**23 Aralık 2026: Kaldığı yerden devam, I/O kartı ve dijital girişler (HMI v1.20.0 / fw0.18)**
- [x] **Kaldığı yerden devam** (fark analizi #12): program alarm, STOP, E-STOP, bağlantı kopması ya da zaman aşımıyla yarıda kalınca yürütücü adımı saklar (`ProgramRunner.resume_point`: program özeti, adım, neden). Program sayfasında **Kaldığı yerden devam** satırı kurtarma adımlarını sırayla gösterir (✓/○ bağlı · CLEAR FAULT · motorlar · referans) ve hepsi tamamken düğme açılır. Onay penceresi adımı ve hareket türünü söyler: kol bulunduğu yerden o adımın hedefine MoveJ / MoveL ile gider, önceki adımlar tekrar edilmez (gripper ve bilek oldukları yerde). Program değişirse (içerik özeti tutmazsa) satır kaybolur; yeni başlatma ve tamamlanma noktayı siler.
- [x] **I/O** (fark analizi #11): firmware fw0.18'de `IO` komutu: boş kalan yalnız-giriş pinleri **GPIO35, GPIO36, GPIO39** (`IO_IN_PINS`; GPIO36 kart v0.4'te Limit 1) ve fiziksel E-STOP pini. Arayüz fw0.18 ve üstünde 5 Hz sorgular (konsola yazmaz), İzleme sayfasında **I/O · dijital girişler** kartı her girişi ve E-STOP pinini canlı gösterir. 34–39'da iç direnç yok: sensör dış pull-up (10 kΩ 3V3'e) ya da pull-down ile bağlanmalı. **Çıkış yok** (kartta boş çıkış pini kalmadı), bu yüzden zorlama da yok. MOCK `di` ile girişleri taklit eder.
- [x] Testler: `test_devam.py` (devam noktası, aynı program şartı, Program sayfasında akış), `test_io.py` (firmware simülasyonunda IO, pin eşliği, ayrıştırma, sessiz sorgu, İzleme kartı).
- Yapılmadı: program adımı olarak "girişi bekle" (Fikir 2 PLC hücresi için sıradaki adım), çıkış ve zorlama (donanım gerekiyor).

**23 Aralık 2026: Operatör / Mühendis rolü, PIN'li (HMI v1.19.0)**
- [x] Fark analizi #7. Üst barda mod düğmesinin yanında **OPERATÖR / MÜHENDİS** düğmesi. Uygulama her açılışta Operatör başlar; Mühendis'e geçiş PIN ister (ilk seferde PIN belirletir, iki kez girilir; 4–8 rakam, 0000 gibi tek rakam tekrarı olmaz). **Otomatik'e geçince** ve **10 dakika dokunulmazsa** Operatör'e döner; düğmeye basınca hemen döner. 5 yanlış PIN 60 sn kilitler.
- [x] **Operatör:** bağlanma, referans alma (home'dayken, kolu düz yap, son poz), jog, program çalıştırma ve düzenleme, mod değiştirme, alarm temizleme, yedek alma. **Mühendis:** kinematik / takım / hareket ayarlarını kaydetme, home pozunu değiştirme (Burayı home yap, Home'u dik duruş yap), kalibrasyonu ayara yazma, firmware yükleme, yedekten geri yükleme, seri konsoldan ham komut (Operatör konsolda yalnız ESTOP, STOP, STAT, CLEAR). Korunan bir düğmeye Operatör basarsa PIN sorulur, doğruysa işlem sürer.
- [x] PIN düz saklanmaz: PBKDF2-SHA256, tuzlu, 120 000 tur (`hmi.ini` `auth/pin`); yedeğe girmez. Bu bir kullanım kilidi, siber güvenlik önlemi değil: **PIN unutulursa** veri klasöründeki `hmi.ini` dosyasından `[auth]` bölümü silinir, sonraki geçişte yeni PIN belirlenir. Kod `robot_hmi/roles.py`; rol `RobotController.role`, PIN denetimi arayüzde.
- [x] Testler `test_roller.py` (PIN özeti ve kuralı, ilk PIN belirleme, yanlış PIN kilidi, boşta dönüş, Otomatik'te dönüş, korunan işlemlerde PIN sorusu, konsol, yedekte PIN olmaması). Testler Mühendis başlar (`conftest.py`), rolü sınayanlar Operatör'e geçer.

**23 Aralık 2026: Manuel modda azaltılmış hız, uç ≤ 250 mm/s (HMI v1.18.0)**
- [x] Fark analizi #6 (ISO 10218-1 manuel azaltılmış hız). Analizin tahmini: %100'de kol uzanmışken J1 jog'u ucu ~345 mm/s'ye, bükük bilekte J4 ~420 mm/s'ye çıkarıyordu (ölçülmedi, hesap). `MANUAL_TCP_MAX_MM_S = 250` (`config.py`), hesap `robot_hmi/speedcap.py`.
- [x] Sınır duruşa göre: eklemin uca kolu (mm/°, Jacobian) kadar kısılır, kol toplu ya da hız düşükken (açılış %25) hiçbir şey değişmez. **Eklem jog'u:** JOG hız oranı kısılır (uzanmış kolda J1 ~%73). **MoveJ / Home'a git / program MoveJ:** firmware MoveJ'nin yol boyunca en yüksek uç hızı hesaplanır, aşarsa aynı hedefe kısılmış hızla S-curve yörünge gider (eski firmware'de hareket reddedilir ve hangi hıza inileceği söylenir); program zincirleri de aynı denetimden geçer. **Bilek servoları (J4–J6):** °/s komutu ve servo jog oranı kısılır. MoveL (100 mm/s) ve XYZ jog (60 mm/s) zaten altında.
- [x] Otomatik modda sınır yok (orada yalnız program koşar). Üst barda hız çubuğunun altında "manuelde uç ≤250 mm/s", jog sırasında ipucu kaç % hızda gidildiğini söyler; MoveJ yavaşlatılırsa Olaylar'a bilgi satırı düşer. Ayarlar > Hareket ve limitler'de değer görünür.
- [x] Testler: `test_manuel_hiz.py` (duruşa bağlı oran, MoveJ tepe hızı, kısılmış yörüngenin sınırın altında kalması, servo hızı, Otomatik'te sınırın olmaması, controller'da JOG ve TRAJ).
- Not: hesap modele dayanır (Montaj1.STEP boyları, eklem hızları); gerçek kolda uç hızı ölçülmedi.

**23 Aralık 2026: Fark analizi hızlı kazançları (HMI v1.17.0)**
- [x] Kullanıcı: fark ve eksik analizindeki (`/mnt/project-files/raporlar/HMI_Fark_ve_Eksik_Analizi.pdf`) kalan işler, E-STOP ile ilgili her şey hariç. Bu sürüm tablo 2–5 ve 9 ile denetimden kalan küçük hatalar.
- [x] **Olaylar:** olay geçmişinde tür süzgeci (Tümü / Hata / Uyarı / Hata + uyarı / Tamam / Bilgi), arama (Türkçe İ/ı duyarsız), sayaç ("12 / 240 olay") ve **CSV** düğmesi: süzülen olaylar `reports\olaylar_<tarih>.csv` (`;` ayraç, UTF-8 BOM: Türkçe Excel'de doğrudan açılır).
- [x] **Yedekle / geri yükle** (Ayarlar > Dosyalar): kinematik ayar, `calibration.json`, programlar ve arayüz tercihleri tek `.zip` (`backups\`). GitHub erişim anahtarı, pencere ve port yedeğe girmez. Her dosyanın SHA256'sı `manifest.json`'da; değiştirilmiş, bozuk ya da beklenmeyen yollu (`../`) yedek reddedilir. Geri yüklemeden önce mevcut durum `geri_yukleme_oncesi_<tarih>.zip` olarak yedeklenir; model ve tercihler hemen uygulanır. Program çalışırken / kol hareket ederken kapalı. Kod `robot_hmi/backup.py`.
- [x] **Ayar bütünlüğü ve değişiklik günlüğü** (ISO 10218-1:2025 5.3.5): `robot_config.json` her kayıtta yanına `robot_config.json.sha256` yazılır; açılışta özet tutmazsa (dosya uygulama dışında değişmiş) Olaylar'a uyarı düşer, Ayarlar > Dosyalar durumu gösterir. Her kayıt değişen alanları `ayar_gunlugu.csv`'ye ekler (tarih, saat, kaynak: Ayarlar / Kalibrasyon / Kontrol / Yedek, alan, eski, yeni).
- [x] **CLEAR FAULT mavi** (IEC 60073): kırmızı yalnız acil durum. Üst bar ve Olaylar'daki iki düğme `reset` rolünde.
- [x] **Metinler:** üst bar "HMI · 6 eksen", pencere başlığı; E301 "1.5 sn" (600 ms yazıyordu); Kalibrasyon girişinde l3 251.1 / yanal 40.9; seri konsolda J5CAL artık var olmayan karta yönlendirmiyor.
- [x] **Küçük düzeltmeler (HMI denetimi):** kilitli alarmda jog ipucu "CLEAR FAULT" der (motor açık diye "Bırakınca durur" yazıyordu); J4/J5/J6/gripper serbestken "tutuyor" yazmaz; Kalibrasyon MoveJ düğmeleri hazır değilken pasif ve durum metni önce kilitli alarmı söyler; referanslı kolda **Burayı home yap** ve **Kolu düz yap** onay ister; program çalışırken ZERO (konsol dahil) reddedilir; Otomatik modda seri konsol tanımadığı komutu göndermez (yeni bir firmware komutu mod kilidini atlamasın); Hazırlık'ta Bağlan, bağlantı kurulurken pasif.
- [x] Testler: `test_fark_hizli.py` (süzgeç, CSV, yedek gidiş-dönüş, gizli anahtarın yedekte olmaması, değiştirilmiş / zararlı yedek, bütünlük, günlük, arayüzden yedek ve geri yükleme, konsol/ZERO kilitleri).

**23 Aralık 2026: Seçili adım düzenlenirken 3B önizleme anlık (HMI v1.16.0)**
- [x] Kullanıcı: "sağ tarafta güncellediğim konumları anlık olarak solda dijital ikizde görmek istiyorum". Program > Seçili adım'da J1–J3 açıları ya da Hareket (MoveJ/MoveL) değiştikçe soldaki Önizleme'de yeşil hayalet kol, adımın numaralı noktası ve ona giren/çıkan yol anlık güncellenir; sağ üstteki "hedef X Y Z" de. Kutuya yazarken Enter beklenmez, ok tuşları ve tekerlek de anında.
- [x] Yalnız görüntü: program, tablo ve robot **Uygula**'ya kadar değişmez (geçici kopya çizilir, komut gitmez). Başka adım seçilince uygulanmamış düzenleme atılır ve ikiz kayıtlı programa döner. "Bu noktaya git" kayıtlı noktaya gider.
- [x] Çizim en sık 30 ms'de bir (`LIVE_PREVIEW_MS`); ok tuşu basılı tutulunca değişiklikler birleşir. Kuru koşu önizlemesi açıkken canlı önizleme durur. Program adımları yalnız J1–J3 açısı taşıdığı için J4–J6 alanı yok (J4 adımı ayrı).
- [x] Testler: `test_program_live.py` (hayalet ve yol, yazarken güncelleme, MoveL düz çizgi, atma ve Uygula, seyreltme, bekleme adımı).

**23 Aralık 2026: Simülasyon 6 eksenli açılıyor (HMI v1.15.3)**
- [x] Kullanıcı: "Simülasyonda da göster" (J5/J6). MOCK, arayüzde J4'lü profil gibi açılıyordu (`gripper=True, j4=True`), J5/J6 satırları hiç görünmüyordu. Artık `esp32dev-6eksen` gibi (`gripper=True, j56=True`): Kontrol > Jog'da J5 "Bilek eğ." ve J6 "Bilek dön." satırları, "J5 J6 0°" ve "J5 J6 bırak" düğmeleri simülasyonda görünür ve çalışır; 3B ikizde bilek döner.
- [x] Test: `test_ui.py::test_simulation_shows_and_drives_j5_j6` (görünürlük, 0°, adım jog, 3B ikiz, bırak, XYZ'de gizlenme).
- [x] Bilinen etki: 1366x768 ve %150 ölçekte Kontrol sayfasının sağ sütunu ~40–60 px kaydırma istiyor (iki satır daha). Gerçek 6 eksen kartında da aynı.

**23 Aralık 2026: Simülasyonda mor pencere çerçevesi kaldırıldı (HMI v1.15.2)**
- [x] Kullanıcı: "mor çerçeveyi iptal edelim". MOCK'a bağlıyken pencereyi saran 3 px mor kenar (v1.14.0) kaldırıldı; durum çubuğundaki **SİMÜLASYON · komutlar robota gitmiyor** rozeti aynen duruyor. Test çerçevenin artık gelmediğini denetler.

**23 Aralık 2026: E-STOP GPIO34'e, J6 GPIO4'e (fw0.17 / HMI v1.15.1)**
- [x] Kullanıcı: "Firmware'i 34/4'e çek". J6 GPIO5'teydi; GPIO5 strapping pini, açılışta kısa PWM verip bilek servosunu seğirtebilir. Boş çıkış pini kalmadığı için E-STOP (yalnız giriş) GPIO34'e, J6 boşalan GPIO4'e alındı.
- [x] Firmware: `ESTOP_PIN = 34`, `pinMode(ESTOP_PIN, INPUT)` (34–39'da iç pull-up yok; dış pull-up 3V3'e: elle kablolamada 10 kΩ, kartta 4.7 kΩ + 1 kΩ/100 nF filtre). Mantık aynı: NC kontak GND'ye, açık = alarm. `J6_PIN = 4`. Varsayılan ve diğer profillerde E-STOP yine kapalı; şu an buton yok, E-STOP yazılımsal.
- [x] Arayüz: F1 pin haritası, Ayarlar > Firmware yükleme profil adları ve notları, sorun giderme satırı. Test: hiçbir pin çakışmıyor, strapping pini (0, 2, 5, 12, 15) kullanılmıyor, E-STOP `INPUT` ile okunuyor. Simülatör açılışta GPIO34'ü dış pull-up gibi HIGH başlatır.
- [x] Kart v0.4: PCB'de E-STOP GPIO34'e, Limit 1 GPIO36'ya, J6 başlığı GPIO4'e. ERC ve DRC 0, Gerber `robot-kart-gerber-v0.4.zip`; üretilmedi.

**23 Aralık 2026: 30 hareketli öğe ve yeni E-STOP tasarımı (HMI v1.15.0)**
- [x] Kullanıcı: "daha fazla GIF ya da widget tarzı şey", 30 öneriden "hepsini yap", "e-stoplara da güzel vurgulu bir tasarım". Ortak parçalar `ui/motion.py`: nabız noktası, kendini çizen tik, kenar parlaması (bir kez / sürekli), düğme üstü ilerleme halkası, bildirim yığını, sayı rozeti, adım şeridi, döngülü kol çizimi (GIF yerine canlı çizim), pencere belirmesi, açılış ekranı.
- [x] **E-STOP:** sarı-siyah uyarı şeritli taban üstünde kırmızı mantar (`widgets.EStopButton`), tamamen statik: animasyon, parlama, dalga yok; basınca aynı karede koyulaşır, `pressed` ile anında çalışır. Beyaz yazı kırmızı zeminde ≥ 4.5:1. STOP ve jog'da efekt yok kuralı aynen.
- [x] Üst bar ve gezinme: telemetri noktası veri geldikçe nabız atar, kesilince griye söner; Bağlan düğmesinde bağlanırken dönen ikon, bağlanınca tik; durum hapı renk geçişi ve hareket sırasında nabız; sağ altta kayan bildirimler (en fazla 3, fare olayı almaz, düğmeleri kapatmaz); Olaylar düğmesinde görülmemiş uyarı/hata sayısı ("pop" ile); güncelleme indirme çubuğu; hız %50'yi aşınca turuncu nabız; açılış ekranı (~0.6 sn, `ROBOT_HMI_NO_SPLASH=1` kapatır).
- [x] Kontrol: görünüm düğmeleri kamerayı kaydırarak döndürür (0.38 sn); kilitli alarmda 3B kartının kenarı kırmızı nabız atar; Git ve Home'a git düğmelerinde hedefe kalan yolu gösteren halka; hazırlık adımı bitince tik çizilir, sıradaki adım kayarak gelir; 3B'de ucun son 2 saniyelik izi incelip söner.
- [x] Program: çalışırken önizlemenin altında adım şeridi (çalışan adım hareket/bekleme/gripper/J4 ilerlemesine göre dolar) ve başlıkta toplam halka; çalışan satır nabız atar; Denetle satırlara sırayla tik/ünlem/çarpı koyar; Kaydet'te tik.
- [x] İzleme: kayıt sürerken yanıp sönen kırmızı nokta ve geçen süre. Kayıt: kayıt yokken 3B alanında döngülü kol çizimi ve "Kayıt aç"; yüklenirken akan çubuk; oynatma alarm aralığındayken çubuk kırmızı atar. Olaylar: yeni satır açılarak girer ve 1 sn vurgulu kalır; rapor düğmesinde tik.
- [x] Kalibrasyon: adım çubuğu akarak ilerler, sayfa kayarak değişir; çok noktalı uyumda sonuç halkası hatanın ne kadar azaldığını gösterir (hesap anlık olduğu için dönen halka yerine sonuç halkası). Ayarlar: kaydedilmemiş değişiklikte Kaydet düğmesi nabız atar; firmware yükleme bitince kart kenarı bir kez yeşil yanar. Genel: kart üzerine gelinince gölge büyür; yardım penceresi belirerek açılır.
- [x] Güvenlik: üste binen katmanların hepsi fare olayı almaz; animasyonlar geçersiz değeri atlar (yakalanmayan hata E-STOP tetiklerdi); sayısal okumalar animasyonsuz.
- [x] İşlemci yükü: telemetri nabzı en sık 3 sn'de bir ve 8 kademeyle (her karede yarı saydam üst bar ve pencere yeniden boyanıyordu), uç izi sönerken 3B saniyede ~8 kare, program sayfasında Duraklat düğmesi her karede yeniden kurulmuyor. Boşta işlemci kullanımı önceki sürümle aynı; yük altında jog tikleri gecikmesin diye.
- [x] 31 yeni test (`test_motion.py`).

**23 Aralık 2026: HMI denetimi düzeltmeleri (PR #46, #49, #51, #52, #56)**
- [x] Kullanıcı: arayüz için ajan ekibiyle uzun süreli test. 1. tur kod + ekran görüntüleri, 2. tur MOCK ile canlı (14 durum, 144 düğme). Raporlar: `/mnt/project-files/hmi-denetim/` (tur1, tur2).
- [x] **Jog (kritik, #46):** ilk tiki reddedilen basılı tut jog'da zamanlayıcı açık kalıyordu; düğme bırakıldıktan sonra kol 14.7 mm gitti, STOP durdurmadı. Zamanlayıcı artık tikten önce başlar.
- [x] **Ayarlar kalibrasyonu ezmez (#49):** model başka yerde değişince (Kalibrasyon "Ayara yaz", uyum) Ayarlar alanları tazelenir; kaydedilmemiş elle düzenleme varsa yalnız değişen alanlar güncellenir.
- [x] **Program koşarken model değişmez (#51):** Ayarlar "Kaydet ve uygula" / "Home'u dik duruş yap" / "Varsayılana dön", Kalibrasyon "Ayara yaz" / "Uyumu ayara yaz" ve Kontrol "Programa ekle" pasif; ipucu nedenini söyler.
- [x] **Ayarlar sığar, oklar görünür (#52):** sütun sayısı kaydırma alanının görünen genişliğinden ve kartların en küçük genişliğinden (1–3); %125'te 366 px, %150'de 104 px kesik kalıyordu. Açılır kutu / sayı kutusu okları `assets/ui/*.svg`.
- [x] **Windows CI kararlılığı (#56):** testlerde otomatik güncelleme kapalı (`conftest.py`), yük altında jog/sayfa kayması testleri zamanlamadan bağımsız.
- [x] **Karar (kullanıcı, 23 Aralık): `JOG_TTL_MS` 150 ms kalıyor.** Bilinen etki: arayüz takılınca (yavaş/meşgul PC) eklem jog tikleri 150 ms TTL'yi kaçırabilir, kol S rampasıyla sıfırdan kalkıp yavaş ilerler. 300 ms önerisi kullanıcı kararıyla uygulanmadı.

**23 Aralık 2026: Manuel/Otomatik mod, SİMÜLASYON göstergesi, alarm neden/çözüm, 3B numaralı yol, Ayarlar kategorileri (HMI v1.14.0)**
- [x] Robot kol arayüzleri araştırma raporunun 14.2 bölümündeki P1 maddeleri (#1, #3, #4, #5, #6). Kullanıcı: "Rapordaki HMI eksiklerini kontrol edelim."
- [x] **Çalışma modu:** üst barda **MANUEL / OTOMATİK** düğmesi, geçiş onaylı; açılışta her zaman Manuel. Otomatik'te jog (eklem, XYZ, J4–J6), elle MoveJ/MoveL, referans alma, gripper ve J4 elle komutları reddedilir (seri konsol dahil), program düzenleme kilitli; yalnız program çalışır, **Home'a git** serbest. Program çalışırken veya kol hareket ederken mod değişmez. Denetim kontrol katmanında (`RobotController.set_op_mode`), arayüz düğmeleri de pasif. Manuel'de hız sınırı v1.18.0'da eklendi (uç ≤250 mm/s).
- [x] **Simülasyon göstergesi:** MOCK'a bağlıyken durum çubuğunda **SİMÜLASYON · komutlar robota gitmiyor** rozeti; gerçek porta bağlıyken **GERÇEK ROBOT** rozeti.
- [x] **Alarm neden ve çözüm:** her alarm öncelikli (Kritik kilitler / Uyarı kilitlemez), Olaylar'da "neden olabilir" ve "ne yapmalı" satırlarıyla, kritik olan üstte; alarm bandı önceliği yazar, nedeni ipucunda. Olaylar sayfasında **Alarm kodları** sekmesi bütün kodları (E1xx–E5xx, W1xx–W2xx) öncelik, neden ve çözümüyle listeler (`faults.py` tek kaynak).
- [x] **3B'de tam program yolu:** Program sayfasındaki ikizde bütün hareket noktaları tablodaki satır numarasıyla, sıraya göre renkli; MoveJ kesikli eğri (eklem arası), MoveL düz çizgi; çalışan adım turuncu halkayla.
- [x] **Ayarlar kategorileri:** soldaki menüde Robot (kinematik, tahrik) · Takım / Gripper · Hareket ve limitler · Sistem (firmware, güncelleme) · Dosyalar. 1366x768'de içerik görünür alanın ~3 katıydı, artık kaydırma yok; kaydedilmemiş kinematik değişiklik menüde nokta ile görünür, firmware önerisi gelince Sistem açılır.
- [x] Açık kalan: #2 E-STOP butonuna "yazılım acil durdurma" alt yazısı (E-STOP tasarımı dalında), #6'daki rol koruması (P2 kullanıcı rolleriyle; v1.19.0'da eklendi).
- [x] Testler: `test_p1_hmi.py` (katalog, mod kilitleri, rozet ve çerçeve, alarm satırları, numaralı yol, kategoriler); ekran görüntüsü aracı her Ayarlar kategorisini ve Otomatik modu da çeker.

**23 Aralık 2026: Bilek modülü v3.1 firmware'de ve dijital ikizde (fw0.16 / HMI v1.13.0)**
- [x] Kaynak: `robot-kol/bilek-modulu/v3.1` (rulmansız; v4 rulmanlı aynı eksenlerde, flanş +5 mm). Bilek montajı J4 servo çerçevesinde; çerçeve `Montaj1.STEP`'ten (22 Ara): J4 servo üstü J3 ekseninden ön kol boyunca **251.1 mm**, ön kol ekseninde (yanal 40.97).
- [x] Geometri: J5 ekseni J4 servo üstünden **41.0 mm** yukarıda J4 eksenini keser; J6 ekseni J5 ekseni boyunca **66.25 mm** kaçık, J5'i keser; flanş yüzü 80.75 mm (v4 85.75), gripper 77 mm. **J4 ile J6 kesişmez: bilek küresel değil**, konum q4 ve q5'e bağlı, q6'ya bağlı değil.
- [x] Kinematik (`kinematics.py`): `WristGeometry`, `fk6` (6 eksen konum + takım yönü), bilek sabitken eşdeğer 3R (`_eff`: J3 → TCP boyu, yanal ofset, J3 açı kayması), böylece MoveL, XYZ jog, çalışma hacmi, zemin ve tekillik denetimleri bilek açılarıyla doğru. `ik_pose`: 6 eksen poz IK, analitik değil yarı analitik (J5 ekseni açısında 1-B tarama + ikiye bölme, her adımda analitik 3R); limit, zemin ve dal seçimi var.
- [x] `l3` anlamı değişti: **J3 → J4 servo üstü** (251.1). Ayar dosyası `design_rev` 3; eski dosyadaki l3 (J3 → çene uçları) yüklenirken 82.4 mm (korna 5.4 + gripper 77) kısaltılır. Kalibrasyonun l3/yanal adımları bileğin katkısını çıkarır.
- [x] 3B ikiz: bilek parçaları (J4 halkası, J5 gövdesi + halkası, J6 gövdesi + halkası, uç flanşı) mesh'e eklendi (`step_to_meshes.py` 3. argüman), J4/J5/J6 kendi eksenlerinde döner, gripper flanşta J6 ile döner. Ayar dosyasında `wrist.enabled` false ise eski görünüm (gripper J4 kornasında).
- [x] Firmware fw0.16: J4 kodu üç servoluk diziye genelleştirildi. `J5`/`J6 a [v]`, `J5OFF`/`J6OFF`, `J5CAL`/`J6CAL`, `JOG 5`/`JOG 6`; telemetriye dört alan. Yeni profil `esp32dev-6eksen` (J4 + J5 + J6 + gripper); `esp32dev-gripper` değişmedi.
- [x] HMI: MOCK J5/J6 (firmware ile satır satır aynı), Kontrol > Jog kartında J5 ve J6 satırları (cihaz bildirince görünür), J5/J6 hareketinde uç zemin payı denetimi, Ayarlar > Firmware yükleme'de "6 eksen bilek".
- [x] Testler: `tests/test_wrist.py` (geometri, FK/IK, poz IK, MoveL, çalışma hacmi, kalibrasyon, mesh–kinematik örtüşmesi, firmware simülasyonu, MOCK sözleşmesi, controller). Eski 3R testleri `tests/kin3r.py` ile bileksiz modelde koşar.
- [x] Nesne al planlayıcısı (`grasp.py`, #48) bilekle tutarlı: J4 artık ucu taşıdığı için J4 ve kol birlikte çözülür (J4 tahmini → IK → yeni J4), hesap modelin planlanan J4'lü kopyasında; plan J5 = J6 = 0° ister. `KinematicModel.tool_axis` takım eksenini verir. J5 ile dikey iniş (`ik_pose` hazır) sonraki adım.
- Yapılmadı: program adımında J5/J6 (program yalnız J4 adımını biliyor), Ayarlar'da J5/J6 orta darbe kartı (şimdilik firmware varsayılanı 1500 µs, ±90°), J6 için kart v0.3'te başlık yok.

**22 Aralık 2026: Dijital ikizde nesneyi otomatik al (bitirme fikir 3, PR #48)**

**22 Aralık 2026: Arayüz animasyonları ve dış bileşen kütüphaneleri (HMI v1.12.0)**
- [x] Kullanıcı: "barların yüzdelikli kısımları animasyonlu, butonlarda basma hissi, daha canlı bir arayüz; eklentileri kur ve uygula". Eklenen bağımlılıklar: **superqt** (BSD) ve **PySide6-Fluent-Widgets** (QFluentWidgets, **GPLv3**: kaynak açık dağıtımda ücretsiz, kapalı/ticari dağıtımda ücretli lisans gerekir). QtAwesome zaten vardı. **qt-material eklenmedi**: tek satırda bütün stil sayfasını kendi temasıyla değiştiriyor, token teması ve WCAG kontrast testleriyle (`test_design.py`) çakışıyor.
- [x] Eklem çubukları (`LimitBar`): değer ve hedef çizgisi yeni açıya 140 ms'de kayar, hareket ederken topuzda hale yanar, limit uyarısı rengi yumuşak geçer. Sayısal okuma ve `value` animasyonsuz, gecikmesiz (yalnız çizim akar).
- [x] Butonlarda basma dalgası (`fx.ripple`): basılan noktadan yayılıp sönen dalga, mevcut parlamanın üstüne. E-STOP, STOP, jog, segment, gezinme ve alarm bandı butonlarına efekt takılmaz; dalga fare olayı almaz, tıklama yutulmaz.
- [x] Gripper kartının başlığında açıklık halkası (QFluentWidgets `ProgressRing`): yay yeni açıklığa akar, tutarken yeşil, gripper yokken gri.
- [x] Firmware yükleme: çipe bağlanırken akan bekleme çubuğu, yazarken yüzdeye akarak dolan çubuk ve yanında yüzde; hata/iptal olursa çubuk kırmızı kalır, yeni denemede temizlenir. Yükle düğmesinde dönen ikon (QtAwesome Spin).
- [x] Onay kutuları yerine kayan anahtar (superqt `QToggleSwitch`): Ayarlar'daki üç seçenek ve 3B kartındaki "Hedefi önizle". Klavye odağında tema halkası çizilir.
- [x] Renkler tema token'larından (`ui/addons.py`); QFluentWidgets'ın kendi açık/koyu teması kullanılmaz. Kütüphaneler kurulu değilse arayüz çökmez, animasyonsuz yerleşik Qt yedeğine düşer. `run_hmi.bat` artık `requirements.txt` değişince eksik paketleri kendisi kurar. PyInstaller spec iki paketi pakete alır.
- [x] 20 yeni test (`test_animations.py`): kütüphanelerin gerçekten yüklü olması, çubuğun akması ve gerçek değerin gecikmesizliği, dalganın silinmesi ve güvenlik butonlarında olmaması, tıklamanın yutulmaması, halka, anahtarların onay kutusu API'si, firmware çubuğunun bekleme/dolma/hata durumları.

**22 Aralık 2026: Dijital ikizde nesneyi otomatik al (bitirme fikir 3, PR #48)**
- [x] Kontrol > Hedefe git > **Nesne al** sekmesi: nesnenin yeri (X, Y, alt yüz Z) ve ölçüsü (genişlik, derinlik, yükseklik, dönme) girilir; nesne 3B ikizde kutu olarak çizilir, erişilemiyorsa kırmızı kutu + kırmızı çarpı + sebep.
- [x] Plan `grasp.py` (saf numpy): yaklaşma (üst yüzün 60 mm üstü), tutma ve kaldırma (80 mm) noktaları, iki dirsek duruşundan takımı en dik olanı, ters kinematik, gripper açıklığı (dar kenar + 8 mm aç, − 1 mm tut), J4 ile çeneleri dar kenara hizalama. Plan sıradan bir program olur: Aç → Bileği çevir → Yaklaş (MoveJ) → İn (MoveL) → Tut → Kaldır (MoveL).
- [x] **Önizle** yalnız 3B ikizde oynatır (gripper açılıp kapanır, J4 döner, tutulan kutu uçla taşınır). **Onayla ve al** yalnız mevcut pozdan önizlenmiş planda açılır; onaydan sonra `ProgramRunner` yürütür, her adım Safety Gate'ten geçer.
- [x] Denetimler: gripper'a sığma (açıklık tahmini 40 mm), zemin payı, eklem limitleri, düz çizgi ve tekillik (`check_program`), gripper tabanının üst yüze değmemesi (eğik takımda iniş kısalır), ön kolun nesneye değmemesi, yaklaşırken kolun nesneyi süpürmemesi, mevcut yasak bölgeler.
- [x] Kinematik tek yerden: yalnız `ctl.model` (`robot_config.json`) ve `config.py` gripper ölçüleri. Yeni bilek (J5) gelince model `tool_axis(deg)` sunarsa planlayıcı onu kullanır (test var). 3R kolda gripper dik inemez: eğim raporlanır.
- [x] Testler: `tests/test_grasp.py` (planlayıcı), `tests/test_pick_ui.py` (sekme, önizleme, onay, STOP). Kamera ile nesne bulma sonraki aşama.

**22 Aralık 2026: Kontrol kartı PCB v0.3**
- [x] v0.2'nin yerine geçti. 100 × 100 mm (önce 150 × 100), pinler firmware'e uyduruldu, E-STOP klemensi ve algılaması eklendi. 74AHCT125, VL53L0X soketi ve ek konnektör kaldırıldı (kullanıcı). ERC ve DRC temiz, üretilmedi. Ayrıntı "Kontrol kartı PCB v0.3" bölümünde.

**22 Aralık 2026: Kontrol kartı PCB v0.2**
- [x] ESP32 + 3 × TMC2209 kontrol kartının şeması ve PCB'si `electronics/robot-kart/` altına eklendi. ERC ve DRC temiz, üretilmedi. Pinleri fw0.15 ile uyuşmuyor; yerini v0.3 aldı.

**18 Aralık 2026: Servolar hızlı ve kesiksiz, gripper ayarı tutarken de geçer (fw0.15 / HMI v1.11.9)**
- [x] Kullanıcı: J4 ve gripper takılarak, ara ara yavaşlayarak gidiyor; servo tek başına "tak tak" giderken bu yazılımla %100'de bile değil, özellikle gripper kapanışı. Sebep: firmware hedefe yavaş rampa çiziyordu. Gripper 100 %/s ve kapanışın son %20'si 25 %/s (tam kapanış 1.6 sn); darbe her 20 ms'de ~28 µs, sonda ~7 µs ilerliyordu, MG90S ölü bandında takılıp kesik gidiyordu. J4'te 60 °/s, çerçevede ~13 µs.
- [x] Gripper Aç/Kapat artık 400 %/s (tam strok 0.25 sn, MG90S'nin kendi hızına yakın) ve sonda yavaşlamaz. Yavaş bölge yalnız yavaş istenen kapanışta (`GRIP p v`, v < 400): **Tut** 30 %/s (15 servoda kesikti), program adımı eskisi gibi 100 %/s + son %20 25 %/s (nesne ezilmesin).
- [x] J4 en yüksek hız 60 → **180 °/s** (hız çarpanıyla). J4 jog dead-man süresi 150 → 300 ms: arayüz bir an takılınca bilek durup yeniden kalkmasın.
- [x] Servo darbesi en fazla 20 ms'de bir (PWM çerçevesi) güncellenir; eskiden her loop'ta (~1 ms) `ledcWrite` çağrılıyordu.
- [x] Kullanıcı: Ayarlar'da gripper'ı 70–180° yaptı, 180'e gelmiyor. Sebep: `GRIPCAL` gripper tutarken reddediliyor (`GRIP_ACTIVE`), arayüz "uygulandı" deyip ayarı **Bırak**'a kadar bekletiyordu; servo eski açılarda (175°/40°) kalıyordu. Artık tutarken de hemen geçer, açıklık % aynı kalır.
- [x] Kullanıcı: Aç kapatıyor, Tut açıyor (Ayarlar: kapalı 180°, açık 70°). Kodda yön ters değil (0 % = kapalı açı, 100 % = açık açı; firmware, MOCK ve arayüz aynı). Eski firmware ayarı almadığında da varsayılan 40° "açık" sayılıyordu, yine kapattı: mekanizma 16 Aralık ölçümünün (40° açık / 180° kapalı) tersine takılı görünüyor. Çözüm Ayarlar'da açıları yer değiştirmek (kapalı 70°, açık 180°); karta not eklendi.

**18 Aralık 2026: 3B ikizde "Ön" gerçek robotun ön yüzü (HMI v1.11.8)**
- [x] Kullanıcı: masada robotun J2 omzundaki delikli beyaz yüz ona bakıyor; ikizde de bu yüzün ekrana baktığı görünüm "Ön" olsun. Bu, eski "Yan" görünümüydü (göz -Y tarafında, +X sağda).
- [x] "Ön" ve "Yan" yer değiştirdi: Ön (-90°, 4°), Yan (0°, 4°, sağdan). 3B ve Üst aynı kaldı; Üst'te ön ekranın altında. Yalnız kamera değişti: kinematik, eksen yönleri, J1 sıfırı ve TCP koordinatları aynı.
- [x] Test: Ön'de kamera -Y'den bakar, +X ekranın sağına düşer; Yan'da +X'ten bakar.

**18 Aralık 2026: Kalkış ve duruşta S eğrili ivme rampası, ivme yarıya indi (fw0.14 / HMI v1.11.7)**
- [x] Kullanıcı: kalkış ve duruştaki titreşim azalsın. Eklem ivmeleri yarıya indi: J1 60 → **30**, J2 30 → **15**, J3 40 → **20 °/s²**.
- [x] Firmware her harekette S eğrisi kurar: ivme 0.15 sn içinde 0'dan tam değere çıkar, duruşta aynı sürede 0'a iner (`ACC_RISE_S`, `setLinearAcceleration`). MoveL davranışı aynı (HMI'da zaten S-curve, yeni ivmeyle planlanıyor).
- [x] Yan etki: bırakınca daha uzun yavaşlar. %25 hızda jog ~0.5° yerine ~1°, %100'de ~7.5° yerine ~15°. XYZ jog'da %100 hızda bırakınca uç duruş yolunda çizgiden ~8 mm sapar (önce ~1 mm); basılı tutarken çizgide kalır. MoveL'de STOP süresi değişmedi (0.5 sn).
- [x] MOCK ve masaüstü simülasyonu aynı rampayı izler; arayüzün duruş mesafesi ve MoveJ süre tahmini S eğrisini hesaba katar. Testler: kalkışın yumuşaklığı, duruş mesafesinin formülle uyumu, MOCK–firmware eşliği, `ACC_RISE_S` eşliği.

**17 Aralık 2026: Servo pinleri GPIO23 / GPIO32, joystick kaldırıldı (fw0.13 / HMI v1.11.6)**
- [x] Kullanıcı: kartında GPIO16 ve GPIO22 yok. J4 bilek servosu **GPIO16 → GPIO23**, gripper servosu **GPIO22 → GPIO32**. E-STOP GPIO4'te kaldı.
- [x] Joystick donanımdan çıkarıldı (kullanıcı); GPIO32 boşaldı. Firmware'den joystick kodu, `JOY_*` pinleri ve `esp32dev-joystick` / `esp32dev-estop-joystick` profilleri kaldırıldı; homing yalnız `JOG` ile.
- [x] Arayüz: Ayarlar > Firmware yükleme profil adı "Bilek ve gripper (J4 GPIO23, gripper GPIO32)", F1 pin haritası, J4 ve Gripper kartlarındaki pin notları. Test, pinlerin çakışmadığını ve joystick kalmadığını denetler.

**17 Aralık 2026: 3B ikiz ekran kartıyla akıcı, pencere düğmeleri sağ üstte, Hazırlık sağda (HMI v1.11.5)**
- [x] Kullanıcı: "dijital ikiz çok yavaş, sanki 15fps". Sebep: ~22 bin üçgen her karede işlemcide (numpy tarayıcı) çiziliyordu; 1270x590'da 6–11 fps. Artık `ui/gl3d.py` (QOpenGLWidget): parça mesh'leri ekran kartına bir kez yüklenir, her karede yalnız eklem dönüşümleri gider; aynı gölgelendirme, 4x kenar yumuşatma. Yazılım GL'de (Mesa llvmpipe) bile 22–37 fps; gerçek ekran kartında ekran tazeleme hızına çıkar. Fare/tekerlek doğrudan yeniden çizim ister, zamanlayıcı hassas.
- [x] GL kurulamazsa ya da çizimde hata olursa (E-STOP kancasına gitmeden) eski yazılımsal yola düşer. `ROBOT_HMI_3D=software` yazılımsal yolu zorlar.
- [x] Kullanıcı: "sol üstteki açma kapama yerini sağ üste taşı". Pencere düğmeleri E-STOP'un sağında, Windows sırasıyla (küçült, büyüt, kapat).
- [x] Kullanıcı: "alttaki büyük kutuyu sağdaki boşluğa taşı". Hazırlık rehberi sağ sütunda Gripper'ın altında. Yalnız sıradaki adım görünür, ilerleme başlıkta ("adım 2/3"); 1920x1080 %100'de 78 px pay kalır (üç adımın hepsiyle 2 px kalıyordu, Windows'ta sığmıyordu). Kısa ekranda önce Hazırlık sola geçer, Gripper Jog'un yanında kalır (`ColumnFit(first=...)`); Hazırlık gizliyken (ör. E-STOP) Gripper tek başına geçebilir.
- [x] Kullanıcı: "j4 ve gripper ... her zaman diğerleri ile birlikte kalsın". J4 satırı ve Gripper kartı her zaman görünür; bağlı değilken ya da firmware sürmüyorsa pasif ve kısa notlu.
- [x] CI Linux'ta testler xvfb + Mesa altında: `test_viewer_gl` gerçek GL çizimini yazılımsal yolla karşılaştırır (benzerlik, hız, hata durumunda geri düşme).

**17 Aralık 2026: 3B ikizde pürüzsüz yüzeyler, yeşil hedef gerçek parçalarla (HMI v1.11.1)**
- [x] Kullanıcı: "üçgen üçgen görmek istemiyorum, düz görünsün". Sebep: QPainter her üçgeni tek renk boyuyordu, kenar çizgisi ekleniyordu ve mesh 4 mm ızgarayla seyreltilmişti. Artık `ui/raster.py` (numpy, z-tamponlu) köşe normallerini piksel başına ara değerler, kenarları 2x2 alt örneklemeyle yumuşatır. Her değişiklik 1x hızlı çizilir (arayüzü bekletmez), 400 ms sakin kalınca bir kez keskin çizilir.
- [x] Mesh CAD'den seyreltmesiz yeniden üretildi (~22 bin üçgen, köşe normalleriyle, 230 KB); yalnız MG996R gövdesi seyreltilir. Silindir ilkelleri de radyal normalle yuvarlak görünür.
- [x] Kullanıcı: "yeşil görünüm eski düz tasarıma göre kalmış". Yeşil hedef önizlemesi artık aynı gerçek parçalarla, yarı saydam çizilir.

**17 Aralık 2026: Gerçek tasarım 3B ikizde, boylar Montaj1.STEP'ten (HMI v1.11.0)**
- [x] Kullanıcı: "J3'ün boyu orijinalde bu değil, tüm parçalar orijinal tasarımdaki gibi olsun". Sebep: eski sürümün kaydettiği `%APPDATA%` ayarında `l3` 190 kalmıştı; 3B görünüm J4 ucunu `l3`'ten geri sayıp ön kolu ~70 mm çiziyordu. Artık J4 ucu tasarım ölçüsünden (J3'ten 256.5 mm) çizilir ve eski varsayılanlar yüklenirken tasarım değerine çevrilir (`design_rev` 2; elle girilen değerlere dokunulmaz).
- [x] Bütün eksenler `Montaj1.STEP`'ten yeniden ölçüldü (silindir yüzlerinden): `h1` 163 → **162.8**, `l2` 246 → **248.2**, J3→J4 korna yüzü 256.5 (aynı), `lateral` 0 → **40.9 mm** (ön kol üst kolun yanında +53.8, J4 mili ön kol ekseninden 9.8 mm içeride). `a1` 0, `l3` 333.5 aynı.
- [x] Kullanıcı: "dijital ikize düz çubuk yerine benim robot kolumun tasarımını koy". `mechanical/step_to_meshes.py` montajdan dört parça çıkarır (taban, J1 gövdesi, üst kol, ön kol + J4 yuvası), sıfır duruşa döndürür, ~3000 üçgene indirir: `hmi/robot_hmi/assets/meshes/robot_meshes.npz` (27 KB). Viewer3D bunları J1–J3 açılarıyla döndürür; gripper J4 korna yüzüne sade çizilir (MakerWorld modeli lisans gereği yok). Dosya yoksa eski silindir modele döner; hayalet (hedef önizleme) ucuz kalsın diye sade modelle çizilir.
- [x] Testler: mesh boyutu/geçerliliği, mesh eklemleri ile kinematiğin örtüşmesi (20 rastgele duruşta uç < 4 mm), bozuk dosyada geri dönüş, çizim süresi, eski ayarın göçü. CI her koşuda 3B görüntülerini `viewer-snapshots` artifact'ı olarak kaydeder.

**17 Aralık 2026: Kontrol sayfası J4 ve gripper düzeni (HMI v1.10.1)**
- [x] Kullanıcı isteği: mavi kaydırıcılar kaldırıldı; J4 ayrı kart yerine **Jog kartında J1–J3 gibi bir satır** (↺/↻, basılı tut ve 0.1°/1°/5° adım, aralık çubuğu Ayarlar'daki sınırı izler). Altında durum satırı ile **J4 0°** ve **J4 bırak**. XYZ çerçevesinde J4 satırı gizli.
- [x] Gripper kartı: kaydırıcı kalktı; **Aç · Tut · Kapat · Bırak** tek sırada, dördü aynı boyda. Açıklık ve durum başlıkta.
- [x] Arayüz testleri güncellendi; yeni test: gripper düğmeleri aynı boyda, kaydırıcı yok; J4 adım jog'u.

**11 Aralık 2026**
- [x] Repo yapısı, montaj STEP dosyası ve STEP analizi (eksenler, link boyları, tork tahmini).
- [x] Firmware iskeleti (ESP32, PlatformIO), 3 eksen.
- [x] İlk HMI (PySide6), MOCK simülatör, ters kinematik, 3B dijital ikiz, exe derleme.

**12 Aralık 2026: HMI v1.2.1**
- [x] Beş sayfalı yeni arayüz: Kontrol, Program, İzleme, Olaylar, Ayarlar.
- [x] Kalıcı home pozu: istenen açıda "Burayı home yap"; dik duruşa atlama hatası giderildi.
- [x] Program kaydetme ve oynatma (MoveJ, MoveL, bekleme), CSV kaydı.
- [x] Kinematik: yanal ofset, tekillik kontrolü, MoveL (düz çizgi), XYZ jog, zemin koruması.
- [x] Güvenlik: kilitli alarm, dead-man jog, heartbeat, Safety Gate, öncelikli komut kuyruğu.

**12 Aralık 2026: Firmware**
- [x] fw0.4: home pozuyla referans (`ZERO j1 j2 j3`), soft limit aşımı ve boşta yüzen joystick hatası giderildi.
- [x] fw0.5: yörünge yürütme (`TRAJ/TP/TRUN`) ve üç eklemli jog (`JOGV`).
- [x] fw0.6: fiziksel E-STOP basılınca sürücüler kapanır, referans silinir.
- [x] Firmware'in masaüstü simülasyonu ve otomatik testleri.

**12 Aralık 2026: Güvenlik ve hata yönetimi (fw0.7 / HMI v1.4.0)**
- [x] Limit koruması: limitin son 3°'sinde hız kendiliğinden kısılır (`WARN LIMIT_NEAR`), limit 1.5° aşılırsa kontrollü duruş + `ALARM SOFT_LIMIT_TRIP`.
- [x] Sürücü/motor hatası: hareket zaman aşımı (`MOTION_TIMEOUT`), hedefe varamama (`STEP_MISMATCH`), TMC2209 `DIAG` pini (`DRIVER_FAULT`, ayrı derleme profili). Hepsi yeni `FAULT_DRV` durumunda kilitlenir.
- [x] Güç kesintisi sonrası: son açılar ve "düzgün durdu mu" bilgisi NVS'e yazılır, açılışta `LAST` satırıyla bildirilir. Referans otomatik gelmez; kol kaymadıysa Kontrol sayfasındaki tek butonla alınır.
- [x] Hata kodu kataloğu (`hmi/robot_hmi/faults.py`): her alarm/uyarı için numara (E101…E501, W101…W202), Türkçe sebep ve "ne yapmalı" metni. Alarm bandı, Olaylar sayfası ve günlük aynı metni kullanır.
- [x] 22 yeni test: firmware simülasyonunda hata enjeksiyonu (motor sıkıştı, adım kaybı, yutulan sürücü komutu, DIAG, güç kesintisi), MOCK ve arayüz tarafı, DIAG için uçtan uca test.

**12 Aralık 2026: Windows kurulum paketi (HMI v1.3.0)**
- [x] Inno Setup betiği (`hmi/installer/RobotHMI.iss`) ve tek tıkla derleme (`hmi/build_installer.bat`).
- [x] Kurulum yöneticilik sormaz, Başlat menüsüne normal ve **MOCK** kısayolu koyar, Program Ekle/Kaldır'da görünür.
- [x] Kaldırma, kaydedilmiş programları ve ölçülmüş ayarları varsayılan olarak **silmez**; sorar.
- [x] Betiğin repoyla kayması 17 testle denetleniyor (sürüm, dosya yolları, bayrak, kullanıcı verisi, .bat hata blokları).
- [x] **Gerçek Windows'ta uçtan uca denendi:** paket derlendi (ISCC 6.7.3, `RobotHMI-Setup-1.3.0.exe`
      ~62 MiB), sessiz kurulum yöneticilik sormadan geçti, üç kısayol ve Program Ekle/Kaldır kaydı
      oluştu, uygulama MOCK'a bağlandı, sessiz kaldırma program klasörünü ve kısayolları temizledi.
- [x] Denemede çıkan üç gerçek hata düzeltildi:
  1. **Veri kaybı:** `[Code]` bölümünde düz `MsgBox` kullanılıyordu; `/SUPPRESSMSGBOXES` ile `MsgBox`
     IDYES döndürdüğü için sessiz kaldırma `%APPDATA%\RobotHMI`'yi **siliyordu**. `SuppressibleMsgBox`
     + varsayılan `IDNO` ile düzeltildi; tekrar denendiğinde veri korundu.
  2. Betik Inno Setup'ı winget'in bıraktığı `%LOCALAPPDATA%\Programs` yolunda aramıyordu.
  3. `.bat` hata blokları `^&` kaçışı yüzünden hiç çalışmıyordu: "testler geçmezse exe üretilmez"
     güvencesi sahteydi (pytest temizlik adımında düşmesine rağmen paket üretildi).

**12 Aralık 2026: Program editöründe geri al/yinele (HMI v1.3.0)**
- [x] Her düzenleme (nokta ekle, bekleme ekle, sırala, düzenle, sil, program adı) geri alınır ve yinelenir.
- [x] `Ctrl+Z` / `Ctrl+Y` (ve `Ctrl+Shift+Z`); yalnızca Program sayfası açıkken ve program çalışmıyorken iş yapar.
- [x] Butonların ipucu son işlemin adını gösterir ("Geri al: P3 silindi").
- [x] "Kaydedilmemiş değişiklik" işareti yığına bağlandı: kaydedilen duruma geri dönünce işaret kalkar.

**12 Aralık 2026: Uçtan uca doğrulama (HMI v1.2.2)**
- [x] Firmware masaüstü simülasyonuna "gerçek seri port" kipi (`fwsim -i`): simülasyon saati duvar saatini takip eder, stdin/stdout seri hattı yerine geçer.
- [x] Gerçek `RobotController` ile gerçek `src/main.cpp` arasında 20 test: bağlan/motor/home, MoveJ, MoveL (TRAJ/TP/TRUN yükleme), XYZ jog, dead-man jog, yazılım ve fiziksel E-STOP, kablo çekme, heartbeat kaybı, program oynatma.
- [x] MOCK ile firmware sözleşme testi: aynı 22 komuta satır satır aynı yanıt (taklit kayarsa test kırılır).
- [x] Derleme profilleri: fiziksel E-STOP ve joystick artık kaynak dosya düzenlemeden, profil seçerek açılıyor.
- [x] Yük altında kararsız olan arayüz testi düzeltildi (buton etkinleşene dek basılır).

**12 Aralık 2026: Yörünge ve kinematik derinleştirme (HMI v1.4.0)**
- [x] **S-curve (jerk sınırlı) profil:** yol parametresi s(t) iki kez yumuşatılır, geometri birebir korunur, ivme sürekli olur. Jerk, yamuk profildeki sıçramanın yaklaşık üçte birinin altında (titreşim azalır).
- [x] **Köşe geçişi (blend):** ardışık aynı tipteki program adımları tek yörünge olarak planlanır; köşe ikinci derece Bezier ile yuvarlatılır, kol durmaz. Adım başına `blend` (MOVE_L'de mm, MOVE_J'de derece), üst sınır komşu parçanın %45'i. Örnek: iki parçalı köşede süre %40 kısaldı, köşe hızı 6 → 32 mm/s.
- [x] **Yumuşak MoveJ:** Ayarlar'dan açılınca MoveJ de firmware'in yamuk rampası yerine S-curve yörünge olarak gönderilir.
- [x] **Erişim ve tekillik denetimi:** Program sayfasında **Denetle** düğmesi programı kuru kuruya planlar; erişim dışı nokta, limit, tekillik, zemin ve kötü blend adım adım bildirilir, tahmini süre verilir.
- [x] **Çalışma hacmi:** `workspace.py` erişilebilir hacmin kol düzlemi kesitini hesaplar (ters kinematik + eklem limitleri + zemin payı; tekillik bölgesi ayrı işaretli). 3B ikizde **Hacim** düğmesiyle görünür, Kartezyen hedef erişilemiyorsa kırmızı çarpıyla gösterilir.
- [x] Firmware'e dokunulmadı: `TRAJ/TP/TRUN` protokolü, soft limitler ve E-STOP aynı. 16 yeni test (S-curve jerk sınırı, blend geometrisi, hacim–IK tutarlılığı, MOCK ve gerçek firmware koduyla uçtan uca blendli program).

**12 Aralık 2026: Kayıt, analiz ve dijital ikiz (HMI v1.6.0)**
- [x] **Kayıt sayfası:** oturum CSV'sini geri yükler, oynatır (0.25x–8x, sürükleme çubuğu, başa al) ve 3B ikizi kayıttan sürer. Dosya okuma ve çözümleme ayrı thread'de, arayüz donmaz.
- [x] **Çözümleme (`replay.py`):** eklem açısı, **hız**, **ivme** ve **tork** grafikleri. Hız/ivme ham telemetriden değil 7 örneklik hareketli ortalamadan türetilir (0.02° sayısallaştırma gürültüsü ikinci türevde ivmeyi boğuyordu); doğruluk analitik sinyalle sınanıyor (%3 hata). Kayıt özeti: en zorlanan eklem, limitin yüzdesi, alarm aralıkları, bozuk satır sayısı. 40 dakikadan uzun kayıt seyreltilerek yüklenir (bellek tavanı 120 bin örnek).
- [x] **Tork tahmini:** noktasal kütle modeli, yerçekimi + atalet. Kütleler STEP analizi varsayımları (J3 motoru 280 g, bilek+gripper 188 g, yük 200 g); **link kütleleri bilinmediği için 0**, bu yüzden tahmin gerçeğin altında kalır (kol tam yatıkken J2 ≈ 2.3 N·m, STEP tahmini 3.4 N·m). J1 dikey eksen olduğu için yalnızca atalet torku taşır.
- [x] **Çarpışma önizlemesi (`collision.py`):** Program sayfasındaki **Önizle** düğmesi programı kuru kuruya planlar, yolu 3B ikizde gerçek hızında oynatır ve çarpışan noktaları kırmızı işaretler. Hiçbir komut gönderilmez (test denetliyor).
- [x] **Yasak bölge (keep-out) kutuları:** `robot_config.json` içindeki `obstacles` listesi (varsayılan boş). Kol üç kapsül olarak modellenir; kutuya olan uzaklık kapsül yarıçapı + payın altına düşerse çarpışma. Ayrıca ön kolun taban kolonuna girmesi denetlenir.
- [x] **Planlanan yol şeridi:** Kontrol sayfasında MoveJ/MoveL hedefi seçilince ucun izleyeceği yol 3B'de şerit olarak çizilir; yol yasak bölgeden geçiyorsa uyarı yazısı çıkar.
- [x] Çarpışma denetimi **Safety Gate'e bağlanmadı**: kol kalınlıkları ölçülmediği için yanlış alarm gerçek hareketi engellemesin. Şu an yalnızca bilgi verir; gerçek gövde ölçüleri girilince bağlanacak.
- [x] 38 yeni test (türev doğruluğu, tork geometrisi, bozuk/eksik CSV, kutu şeması, önizleme nokta tavanı, grafik dizilerinin sabit boyu, önizlemede komut gönderilmemesi).

**12 Aralık 2026: Kalibrasyon sihirbazı, yardım ve otomatik derleme (HMI v1.5.0)**
- [x] Yeni **Kalibrasyon** sayfası (Ctrl+6, altı adım): redüktör oranı, eklem limitleri, `l3` ve yanal ofset, çok noktalı uyum, özet.
- [x] Ölçülen `l3` ve yanal ofset `robot_config.json`'a yazılır; redüktör oranı ve eklem limitleri kodda sabit olduğu için `calibration.json` ve Markdown rapora yazılır.
- [x] Çok noktalı uyum: 6–10 ölçülen uç noktasına `h1`, `l2`, `l3` ve yanal ofseti Gauss-Newton ile oturtur (saf numpy, `calibration.py`).
- [x] Uygulama içi yardım (**F1**): başlarken, güvenlik, pin kılavuzu ve ilk enerji sırası, kalibrasyon, komutlar, kısayollar, sorun giderme tablosu.
- [x] Olaylar sayfasından tek tıkla **Markdown rapor**: sürüm, durum, kinematik model, kalibrasyon ve olay geçmişi tek dosyada (`reports\` klasörü).
- [x] GitHub Actions: her itmede testler (Linux + Windows) ve dört firmware profilinin derlenmesi; etiketle Windows exe ve kurulum paketi.
- [x] 55 yeni test (toplam 211): kalibrasyon matematiği, rapor, yardım metninin firmware pin haritasıyla tutarlılığı, sihirbazın arayüz akışı.

**12 Aralık 2026: Otomatik güncelleme (HMI v1.7.0)**
- [x] Açık dalların hepsi tek dalda birleştirildi (yörünge/kinematik, güvenlik, kayıt-analiz, kalibrasyon, firmware düzeltmeleri). Arayüz yedi sayfa: `Ctrl+1..7`.
- [x] `updater.py`: GitHub yayın kontrolü, indirme, **SHA256 doğrulama**, Inno Setup paketiyle sessiz kurulum (`/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS`), portable exe için kapanışta dosya değiştirme. Ağ işi ayrı thread, arayüz donmaz.
- [x] Üst barda **Güncelle · v…** düğmesi; kurulum yalnızca robot boştayken (bağlantı yok, program çalışmıyor, kayıtsız değişiklik yok). Kullanıcı verisi (`%APPDATA%\RobotHMI`) korunur.
- [x] Ayarlar > **Güncellemeler**: kanal (kararlı / geliştirme), otomatik kontrol, şimdi kontrol et, sürüm notları bağlantısı.
- [x] `release.yml` artık main'e her itmede de çalışır: testler + exe + kurulum paketi + `latest.json` (sürüm, commit, SHA256) ve `dev` ön-sürümünün tazelenmesi. Etiket kararlı yayın açar.
- [x] 28 yeni test (sürüm karşılaştırma, kanal, bozuk özet, özeti olmayan dosya, servis sinyalleri, üst bar düğmesi, kurulum engeli, akış betiği).

**12 Aralık 2026: Arayüzden firmware yükleme (HMI v1.7.0)**
- [x] Ayarlar sayfasında **Firmware yükleme** kartı: profil seç, port seç, **Yükle**. PlatformIO kurmak gerekmez; yükleme `esptool` ile yapılır (`pip install -r requirements.txt` ile gelir).
- [x] Yüklenen dosya **birleşik imaj**: bootloader + bölüm tablosu + uygulama tek `.bin`, 0x0'a yazılır. `firmware/tools/merge_bin.py` üretir, yanında `manifest.json` (fw sürümü, boyut, sha256).
- [x] `.bin`'ler GitHub Actions'ta derlenir (`.github/workflows/firmware.yml`, dört profil); artifact olarak iner, `v*` etiketinde Releases'e eklenir. `hmi/robot_hmi/assets/firmware/` içine konursa exe'ye gömülür ve arayüz kendiliğinden bulur. Pakette yoksa `.bin` elle seçilir.
- [x] Güvenlik: program çalışıyorken veya kol hareket ederken yükleme reddedilir; onay penceresi tork kaybını hatırlatır; yükleme başlarken bağlantı düzgünce kapanır (STOP + BYE), bitince aynı porta geri bağlanır. E-STOP profilinde "buton bağlı değilse sürekli alarm verir" uyarısı kartta yazar.
- [x] esptool ayrı süreçte çalışır: arayüz donmaz, **İptal** süreci gerçekten öldürür, esptool çıktısı kartta görünür. Hata metinleri Türkçeye çevrilir ("BOOT düğmesini basılı tut", "port başka programda", "esptool kurulu değil").
- [x] Cihazın `BOOT` satırındaki sürüm artık durum deposunda tutuluyor (`snapshot().fw`).
- [x] 26 yeni test: komut satırı ve ofset, ilerleme/çip ayrıştırma, iptal, hata çevirisi, manifest ve sha256 denetimi, profil listesinin `platformio.ini` ile kaymaması, ekransız arayüz senaryoları (kilitlenen butonlar, iptal, MOCK'ta geri bağlanmama).
- Not: gerçek bir ESP32'ye hiç yüklenmedi (donanım yok); testler sahte süreçle koşuyor.

**12 Aralık 2026: Arayüz tasarım sistemi (HMI v1.8.0)**
- [x] Dört paralel incelemeyle 118 bulguluk UI/UX denetimi: kontrast, odak, tutarsız stiller, güvenlik etkisi.
- [x] Token tabanlı tasarım sistemi (`theme.py`): 4/8 px ızgara, 6 tipografi adımı, tek kaynaklı durum renkleri, WCAG AA kontrast (en az 4.5:1 metin, 3:1 bileşen sınırı).
- [x] `* { outline: none; }` ve 17 `setFocusPolicy(NoFocus)` kaldırıldı; klavye odak halkaları geri geldi. E-STOP/STOP ve jog butonları bilerek odaksız kaldı.
- [x] Fusion paleti koyuya çekildi (`dark_palette()`): `QTextBrowser` ve tema dışı bileşenler artık okunur.
- [x] Paylaşılan bileşenler: `Card`, `FieldRow`, `KeyValueGrid`, `StatePill`, `Toolbar`, `Segmented`, `badge()`, `empty_state()`, `icon_button()`, `hsep()`. Sayfa içi sert kodlanmış stiller kaldırıldı.
- [x] Yedi sayfanın tamamı elden geçirildi: program sayfası boş durum/iki satır çalıştırma kartı/"Önizle" ikonu ayrıldı; izleme/kayıt grafiklerinde çizgi deseni ve gösterge; olaylarda alarm rozeti; kalibrasyon/ayarlarda onay diyalogları ve kaydedilmemiş değişiklik koruması; 3B ikiz renkleri token'a bağlandı; firmware kartında odak/ipucu.
- [x] Üst bar dar pencerede (< 1180 px) marka bloğunu gizleyerek E-STOP taşmasını önler.
- [x] Renk körü uyumlu grafik serisi: üç renk birbirinden en az 1.2:1 ayrık, her biri arka plandan ≥ 3:1.
- [x] 42 yeni tasarım testi (`test_design.py`): kontrast, token taraması, sert kodlanmış renk/font denetimi, odak kuralları, E-STOP önceliği, ikon kataloğu, durum/seviye tabloları.

**16 Aralık 2026: J4 bilek servosu ve sade gripper modeli (fw0.12 / HMI v1.10.0)**
- [x] Kullanıcı isteği: gripper'ı döndüren MG996R (J4) arayüze ve firmware'e. Sinyal **GPIO16**, sınır **±90°** (180° dönüş, Ayarlar'dan daraltılır). Eksen `Montaj1.STEP`'ten: J4 ön kol ekseni etrafında döner (roll), uç bu eksen üzerinde; kol 3R kalır, yalnız `l3` değişir.
- [x] `l3` 190 → **333.5 mm**: J3 ekseninden J4 kaplin ucuna 256.5 mm (montaj) + gripper tabanı 42 + çene 35 mm (kullanıcının ölçüleri). Montajda ~28 mm yanal kaçıklık var; varsayılan 0 bırakıldı, kalibrasyonla ölçülecek.
- [x] Firmware: `j4.h` (LEDC kanal 1, 50 Hz), `J4`, `J4OFF`, `J4CAL`, `JOG 4`; hız sınırı 60 °/s (hız çarpanıyla); STOP/E-STOP/`EN 0`/HB kaybı J4'ü bulunduğu açıda tutar; açılışta serbest. Telemetriye iki alan. Varsayılan firmware değişmedi (`ERR NO_J4`).
- [x] `esp32dev-gripper` profili artık J4'ü de sürer: "Bilek ve gripper (J4 GPIO16, gripper GPIO22)".
- [x] HMI: Kontrol'de **J4 · Bilek** kartı (kaydırıcı, −/+ jog, 0°, Bırak; v1.10.1'de Jog kartına satır olarak taşındı), Ayarlar'da J4 kartı (orta darbe µs, min/max), 3B görünümde J4 yuvası ve **sade gripper** (taban 50×32×42, iki çene 35×15×5 mm; açıklık telemetriden, J4 açısıyla döner). Gripper'ın gerçek modeli lisans gereği repoya konmadı.
- [x] Uç 143.5 mm uzadığı için tork tahmini arttı (link kütlesi 0 ile): kol yatayken J2 ≈ 2.9 N·m, **J3 ≈ 1.27 N·m** (önce 0.72).
- [x] Program'a **J4 adımı** (Program > Bilek J4; dosya şeması v4), süre tahmini ve önizleme J4'ü sayar.
- [x] 46 yeni test (`test_j4.py`): üç derleme varyantı, MOCK ↔ firmware sözleşmesi, hız sınırı, dead-man jog, duruşta tutma, kalibrasyon doğrulaması, TCP boyu ve IK, program adımı; gerçek firmware koduyla al-çevir-bırak programı ve J4 adımında E-STOP. 5 arayüz testi (`test_ui.py`): J4 kartı, Ayarlar, Program adımı, 3B takım.

**16 Aralık 2026: Gripper gerçek parçaya uyarlandı (fw0.11)**
- [x] Parça: MakerWorld "Robotic gripper with MG90S" (kremayer-pinyon, tek MG90S). Kullanıcı Arduino Leonardo'da ölçtü: **40° tam açık, 180° tam kapalı**. Firmware kapalıyı **175°** alır (servo uçta zorlanmasın).
- [x] Açı → darbe: 0° = 500 µs, 180° = 2400 µs (`Servo.attach(pin, 500, 2400)` ile aynı). Açık 922 µs, kapalı 2347 µs. `GRIPPER_OPEN_DEG` / `GRIPPER_CLOSED_DEG` derleme sabiti; Ayarlar > Gripper artık **derece** ister.
- [x] **Nesneyi ezmeden tutma** (ek donanımsız): kapanırken hedefe son %20'de hız 25 %/s'ye düşer; `GRIP p v` ile hız seçilir (5–100 %/s); `GRIPHOLD` gripper'ı olduğu yerde dondurur. Kontrol sayfasında **Tut** düğmesi: basılıyken yavaşça kapanır, bırakınca o açıklıkta durur. Program'daki gripper adımı gripper'ın **şu anki açıklığını** (nesneye göre öğretilen) alır; tam kapatmaz.
- [x] Donanımlı seçenek (yapılmadı, kullanıcıya soruldu): servo akımını ölçüp (INA219 ya da şönt + ESP32 ADC) nesneye değince otomatik durmak.

**13 Aralık 2026: Gripper altyapısı (fw0.11)**
- [x] Kullanıcı isteği: "gripper mekanizması gelince uygulamaya onu da ekliycez, tüm temelleri at". Donanım yok; seçilen varsayılan **hobi servo (PWM)**, sinyal **GPIO22** (boşta, strapping değil).
- [x] Firmware: `gripper.h` sürücü katmanı (`GRIPPER_TYPE`: `NONE`/`SERVO`; `STEPPER` yeri ayrıldı, seçilirse derleme durur). Komutlar `GRIP`, `GRIPOFF`, `GRIPCAL`; hız sınırı 100 %/s; STOP/E-STOP/`EN 0`/heartbeat kaybı gripper'ı **bulunduğu yerde dondurur** (nesne düşmez). Telemetriye iki alan eklenir.
- [x] **Varsayılan firmware değişmedi:** gripper komutları `ERR NO_GRIPPER`, telemetri 9 alan, GPIO22'ye dokunulmaz. Gripper ayrı profilde: `esp32dev-gripper` (Ayarlar > Firmware yükleme kartında "Gripper (servo, GPIO22)").
- [x] HMI: Kontrol sayfasında **Gripper** kartı (yalnız cihaz gripper bildirirse görünür: Aç/Tut/Kapat/Bırak; v1.10.1'de kaydırıcı kaldırıldı), Program'a `GRIPPER` adımı (dosya şeması v3; gripper adımı yoksa v2 yazılır, eski sürümler okur), Ayarlar'da servo darbe ayarı (µs), MOCK'ta gripper ve J4 var.
- [x] Program düzenleyicide geri al artık köşe yuvarlatmasını (`blend`) silmiyor (`_clone` hatası).
- [x] 46 yeni test (`test_gripper.py` ve arayüz): iki derlemenin davranışı, MOCK ↔ firmware sözleşmesi, gerçek firmware koduyla al-bırak programı.

**13 Aralık 2026: Akım test yazılımı, boşta sürücü bırakma (fw0.10)**
- [x] Belirti: motorlar dururken cızırtı, arada rastgele duran motor. Sebep: `PDN` 3V3'te, TMC2209'un duruş akımı düşürmesi kapalı; sürücü dururken tam akım verir, ısınır ve aşırı sıcaklıkta kendini kapatabilir.
- [x] UART bağlı olmadığı için firmware akımı **düşüremez**; boşta kalan eklemin `EN`'ini bırakabilir (akım 0).
- [x] Kullanıcının isteğiyle **ayrı imaj**: varsayılan firmware eskisi gibi (tork hep tutulur). Yeni davranış **Akım test yazılımı** profilinde: `esp32dev-akim-test` (`IDLE_RELEASE_MS=2000`, yalnız J1). Ayarlar > Firmware yükleme kartında bu adla seçilir; `BOOT robot-kol fw0.10 akim-test` satırıyla kendini belli eder.
- [x] Hareket komutu (`JOG`, `JOGV`, `MOVEJ`, `TRUN`, joystick) gelince bırakılmış sürücü **önce** açılır, sonra adım verilir. Referans korunur (sürücü mikroadım sayacını tutar). Protokol ve telemetri değişmedi: `en=1` kalır.
- [x] J2/J3 varsayılan kapalı: yerçekimi yükü taşırlar, bırakılırsa kol düşer. Onlar için kalıcı çözüm donanımda (`PDN` → GND).
- [x] Simülasyon sürücü kapalıyken adım verilirse `SIMERR` yazar; tüm senaryolar bunu hata sayar. 7 yeni test (beş profilin derlenmesi dahil).

**13 Aralık 2026: Kontrol ve Program sayfası düzeni, hız çubuğu**
- [x] Kontrol: **Sürücü** kartı Jog'un üstüne alındı. Kart içindeki sekme/yığın sayfaları artık pencere zeminini (koyu blok) değil kartın rengini alır (`QStackedWidget#pages` yalnız ana sayfa yığını).
- [x] Program: **Önizleme** solda büyük alan; sağ sütunda Çalıştır, Adımlar ve en altta Seçili adım (kısa pencerede sağ sütun kayar). Kart içindeki tablolar kartla aynı zeminde, satırları zebra ayırır.
- [x] Üst bar hız çarpanı `SpeedBar`: 200–320 px, dolgu ve tutamaç yeni değere kayarak gider, üzerine gelince tutamaç büyür ve hale belirir, %50 üstünde dolgu uyarı rengine geçer; zemin boyanmaz.
- [x] 3 yeni arayüz testi (yerleşim sırası, kart zemini piksel denetimi, hız çubuğu animasyonu ve tıklama).

**13 Aralık 2026: Buton efekti kendiliğinden E-STOP tetikliyordu (v1.9.0.16 hatası)**
- [x] Belirti: aynı butona ikinci basışta (ör. Bağlan) Olaylar'da "Beklenmeyen hata (TypeError): acil duruş gönderildi" ve ESTOP x3.
- [x] Sebep: `fx.py` nabız animasyonunun anahtar değerleri tek tek kurulurken Qt bitmiş animasyonda ara adımda geçersiz değer (None) yayınlıyor, `float(None)` TypeError atıyor; yakalanmayan hata kancası da güvenlik gereği E-STOP gönderiyor.
- [x] Düzeltme: anahtarlar tek seferde veriliyor, efekt ve hız çubuğu geçersiz değeri atlıyor.
- [x] Arayüz testlerine kanca denetimi: slot/olay süzgecindeki yakalanmayan her hata artık testi düşürüyor (önceden Qt'de sessizce geçiyordu).

**13 Aralık 2026: İkonlar ve animasyonlar (QtAwesome)**
- [x] Kullanıcı kararı: mevcut tema korunur, QFluentWidgets kullanılmaz (tüm arayüzü yeniden yazdırır; ticari olmayan kullanımda GPLv3, ticari kullanımda ücretli lisans).
- [x] İkonlar **QtAwesome** (MIT) Phosphor setinden (`icons.QTA`); paket yoksa eski SVG çizimlerine düşer, ad kataloğu aynı. PyInstaller paketine ikon fontları eklendi (`RobotHMI.spec`).
- [x] `fx.py`: butonların üzerine gelince yumuşak hale, basınca kısa nabız (birincil mavi, tehlike kırmızı); efekt yalnızca gerektiği sürece takılı. **E-STOP, STOP ve jog butonlarına efekt takılmaz**, olay süzgeci hiçbir olayı yutmaz.
- [x] Sayfa geçişi: yeni sayfa 24 px sağdan kayarak yerine oturur (190 ms).
- [x] 4 yeni test (ikon eşlemesi, parlamanın gelip kalkması, güvenlik butonları, sayfa geçişi).

**13 Aralık 2026: Pin haritası kullanıcının kablolamasına göre (fw0.9)**
- [x] STEP J1/J2/J3 = 25/14/18, DIR = 26/13/19, EN her sürücüye ayrı = 27/33/21 (eskiden ortak GPIO13). Joystick X/Y/SW = 34/35/32; X henüz kullanılmıyor.
- [x] Her EN hattına ayrı 10 kΩ pull-up (R1–R3). GPIO14 açılışta kısa PWM verir; pull-up yoksa J2 açılışta adım atabilir.
- [x] Uygulama içi yardım (F1), firmware yükleme uyarısı ve servo önerisi (16/17/22) yeni haritaya göre. Pin çakışması ve strapping pini kullanımı testle denetleniyor.

**13 Aralık 2026: Kendini güncelleyen HMI (v1.9.0)**
- [x] **Sürüm tek kaynaktan:** `config.VERSION` (= CI'nın yazdığı `BUILD_VERSION`, yoksa `APP_VERSION`). Ayarlar, yardım, rapor, `--version` ve güncelleme karşılaştırması bunu okur; önceden Ayarlar hep `v1.8.0` gösteriyor ve güncelleyici kurulu derlemeyi `1.8.0` sanıp aynı paketi yeniden "yeni" buluyordu.
- [x] Sürüm karşılaştırması dört alanlı: `1.8.0` = `1.8.0.0`, `1.9.0.12` > `1.9.0.11`.
- [x] **Özel depo:** depo private olduğu için GitHub yayınları anahtarsız 404 veriyordu, güncelleme hiç gelmiyordu. Ayarlar > Güncellemeler'e **erişim anahtarı** alanı (fine-grained token, yalnızca bu depo, `Contents: Read-only`). Anahtar varsa dosyalar API varlık adresinden indirilir; anahtar yönlendirilen depolama adresine gönderilmez. 404/401 için açıklayıcı Türkçe mesaj.
- [x] **Kurulum:** üst bardaki **Güncelle · v…** tek tık (onay penceresi yok; robot boşta değilse yine reddedilir). Düğmeye basılmazsa indirilen paket **uygulama kapanırken** sessizce kurulur (Ayarlar'dan kapatılabilir), bir sonraki açılışta yeni sürüm.
- [x] **Firmware önerisi:** bağlanınca `BOOT` satırındaki sürüm paketle gelen `.bin`'den eskiyse bir kez uyarı verir, Firmware yükleme kartını işaretler ve portu seçer. Yükleme yine elle ve onayla; **motorlar açıkken reddedilir**. Son yüklenen profil hatırlanır.
- [x] 35 yeni test (`test_autoupdate.py`).

**13 Aralık 2026: Heartbeat bekçisi düzeltmesi (fw0.8)**
- [x] fw0.7 bağlanır bağlanmaz rastgele bir anda `ALARM FAULT_COMM_TIMEOUT` (HMI'da E301) veriyordu. Neden: `loop()` başında alınan `now` ile `HB` işlenirken `handleLine()`'ın okuduğu `millis()` farklı milisaniyeye düşerse `now - lastHbMs` işaretsiz farkı ~4·10⁹'a taşıyordu. Bekçi artık `(int32_t)(millis() - lastHbMs)` ile bakıyor; gerçek heartbeat kaybı (600 ms) aynen yakalanır.
- [x] Simülasyona `!RXTICK 1` eklendi (satır sonu okununca saat 1 ms ilerler); 1 yeni test bu durumu ve gerçek kaybı birlikte sınar.

**12 Aralık 2026: Elektronik**
- [x] Blok diyagramı, malzeme listesi (BOM), akım bütçesi, bağlantı tablosu.

## Çalışma kuralları

- Türkçe, kısa ve net cevap ver.
- Parametreleri doğrudan kullanılabilir ver (modül, diş sayısı, pin, komponent değeri).
- "Açık konular" bölümündeki değerleri doğrulanmış kabul etme.
- "Öneri" etiketli bilgiler henüz onaylanmadı.
- Mekanik bölümü kullanıcı "tasarım bitti" diyene kadar değişmez. O zaman STEP yeniden yüklenir ve eksenler, link boyları, kütle ve tork yeniden doğrulanır.
- Kullanıcıya ekran görüntüsü gönderme; gerçek uygulamayı ver. Testleri sen yap, kullanıcı yalnızca kurup kullanır.
- Yeni doküman dosyası açma; bu dosyayı güncelle. Sürüm veya durum değişirse `README.md` tablosunu da güncelle.
- İş bitince "Yapılacaklar planı"ndaki maddeyi işaretle, "Yapılanlar"a ekle ve "Kaldığımız yer"i tarihiyle güncelle; başka yerde ayrı yapılacak listesi tutma.

## Prototip 1 kapsamı

İlk prototip yalnızca J1–J3 (NEMA17 + TMC2209). Servolar kapsam dışı; J4 bilek servosu ve gripper `esp32dev-gripper` profilinde (fw0.12), bilek modülü J5/J6 `esp32dev-6eksen` profilinde (fw0.16) hazır. Kinematik 6 eksen; bilek sabitken J1–J3 planlayıcıları eşdeğer 3R ile çalışır (aşağıda "Bilek modülü").

## Repo yapısı

| Yol | İçerik |
|---|---|
| `CLAUDE.md` | Tüm dokümantasyon (bu dosya) |
| `README.md` | GitHub ana sayfası: kısa tanıtım ve bağlantılar |
| `mechanical/` | CAD dosyaları. `Robot Kol Github Claude.zip` = montaj STEP (zip) |
| `electronics/` | `blok_diyagrami.svg` (prototip 1 bağlantıları), `robot-kart/` (kontrol kartı PCB'si, KiCad 10). BOM ve bağlantı tablosu bu dosyada |
| `.github/workflows/` | `test.yml` (her itmede testler ve firmware derlemesi), `release.yml` (Windows exe + kurulum paketi + `latest.json`; main'de `dev` ön-sürümü, etiketle kararlı yayın), `firmware.yml` (ESP32 `.bin` imajları) |
| `firmware/` | ESP32 PlatformIO projesi (`src/config.h`, `src/main.cpp`, `platformio.ini`), masaüstü simülasyon (`test/host/`) ve birleşik imaj üreteci (`tools/merge_bin.py`) |
| `hmi/` | Windows HMI (Python/PySide6): `robot_hmi/`, `tests/`, `run_hmi.bat`, `run_tests.bat`, `build_exe.bat`, `build_installer.bat`, `installer/RobotHMI.iss`, `RobotHMI.spec`, `version_info.txt`, `requirements.txt`, `requirements-dev.txt` |

## Yol haritası

### Yapılacaklar planı

Kalan işlerin tek listesi burasıdır; biten madde işaretlenir. Bir aşamanın **bitti ölçütü** sağlanmadan sonrakine geçilmez. **(K)** = kullanıcı, **(C)** = Claude. Ölçütlerdeki sayılar öneridir.

```mermaid
flowchart LR
    A0["0 Ölçü ve MOCK"] --> A4["4 Tek motor"]
    A1["1 Mekanik karar, baskı"] --> A5["5 Üç eksenli kol"]
    A2["2 Elektronik"] --> A3["3 Motorsuz test"] --> A4 --> A5 --> A6["6 Kalibrasyon"] --> A7["7 Bilek ve gripper"]
    A8["8 Yazılım iyileştirme"] -.-> A6
```

**Aşama 0: Ölçü ve MOCK denemesi** (donanım gerekmez)

- [ ] (K) HMI'ı **MOCK** ile dene: home, eklem jog, XYZ jog, MoveL, program kaydet/oynat, E-STOP ve CLEAR FAULT.
- [x] (C) J3 ekseninden uca (TCP) mesafe `Montaj1.STEP` ve gripper ölçülerinden: `l3` = 333.5 mm (16 Aralık). (K) Gerçek kolda cetvelle doğrula.
- [ ] (K) Yanal ofseti doğrula (`lateral`, `Montaj1.STEP`'ten 40.9 mm): kol dikken ucun taban ekseninden yana kaçıklığı, kol ileri bakarken sol +.
- [ ] (K) İki değeri Ayarlar'a gir ve bildir (ya da Kalibrasyon sayfasının 4. adımını kullan: dik duruşta uç yüksekliğini ve yana kaçıklığı girince ikisini kendisi yazar). (C) Paketle gelen `robot_config.json` değerlerini güncelle.
- **Bitti ölçütü:** MOCK'ta bir program baştan sona çalışıyor, iki ölçü girilmiş.

**Aşama 1: Mekanik kararlar ve baskı**

- [x] (K) Taban tahriki: yalnızca redüktör (38.4:1), 14/45 ek dişli yok. Firmware ve HMI zaten buna göre.
- [x] (K) CAD'de 14/45 taban dişlileri varsa kaldır; redüktör çıkışı tabana doğrudan bağlanır.
- [ ] (K) Omuzdaki iki 348 cm³ parçayı hafiflet, J3 motorunu omuza yaklaştır (Açık konular 2).
- [ ] (K) "Tasarım bitti" de ve yeni STEP'i yükle. (C) Eksenler, link boyları, yanal ofset, kütle ve torku yeniden hesapla.
- [ ] (K) Parçaları bas, üç redüktörü topla, pimleri (M4x14) ve yağlamayı yap.
- **Bitti ölçütü:** her redüktör boşta takılmadan dönüyor; J2 tork payı gerçek kütlelerle en az 1.5x.

**Aşama 2: Elektronik**

- [x] (C) BOM ve ayrıntılı bağlantı tablosu (Elektronik bölümünde).
- [x] (K) Kaynağın etiketinde **24 V DC** yazdığını doğrula.
- [x] (K) BOM'daki "Alınacak: zorunlu" listesini al.
- [x] (K) Bağlantı tablosuna göre bağla; motorları henüz takma.
- [x] (K) Multimetre kontrolü (enerjisiz): 24 V–GND, 5 V–GND ve 3.3 V–GND arasında kısa devre yok; tüm GND'ler ortak.
- [ ] (K) LM2596'yı yüksüz 5.0 V'a ayarla. HMI ile çalışırken JP1 sökülü kalır.
- **Bitti ölçütü:** kısa devre yok; E-STOP basılınca VM 0 V'a iniyor, ESP32 açık kalıyor.

**Aşama 3: Motorsuz test** (motor fişleri takılı değil)

- [ ] (K) fw0.11'i yükle: **Ayarlar > Firmware yükleme** kartından `esp32dev` profili (buton henüz bağlı değil), ya da `cd firmware && pio run -t upload`. Seri ekranda / Olaylar konsolunda `BOOT robot-kol fw0.11` görünmeli.
- [ ] (K) HMI ile bağlan: telemetri ~40 Hz, durum "Referans yok".
- [ ] (K) EN pinini ölç: açılışta ~3.3 V, **Motorları aç** sonrası ~0 V, **Motorları kapat** sonrası ~3.3 V.
- [ ] (K) E-STOP butonunun 2. kontağını GPIO34–GND'ye bağla, GPIO34'ten 3V3'e 10 kΩ pull-up ekle (kartta hazır), sonra `esp32dev-estop` profilini yükle (arayüzden ya da `pio run -e esp32dev-estop -t upload`) (buton takılı değilken bu profil sürekli alarm verir; kaynak dosyada değişiklik gerekmez).
- [ ] (K) Buton testi: bas → alarm, EN ~3.3 V; bırak → motorlar kendiliğinden açılmaz; CLEAR FAULT → Motorları aç → home ile geri gelir.
- [ ] (K) İsteğe bağlı: TMC2209 `DIAG` pinlerini üç boş GPIO'ya bağla, `config.h` içinde `DIAG_PINS` yaz ve `pio run -e esp32dev-diag -t upload` (sürücü arızası alarmı için).
- [ ] (K) Üç sürücünün Vref'ini ~1.1 V'a ayarla (0.11 Ω sense dirençli modül; kendi modülünü kontrol et).
- **Bitti ölçütü:** yazılım ve fiziksel E-STOP ile USB çekme denemelerinin hepsi alarm veriyor.

**Aşama 4: Tek motor, masada** (redüktörlü, kola bağlı değil; J1, J2, J3 için ayrı ayrı)

- [x] (K) Enerjisizken bobin çiftlerini ölçüp motoru tak.
- [ ] (K) Hız %10, eklem jog 1°: yönü kontrol et. Ters ise (C) `DIR_INVERT`.
- [ ] (K) 90° MoveJ ver, çıkışı açıölçerle ölç (90° = 30720 mikroadım). Kalibrasyon sayfası 2. adımı bunu yapar ve gerçek redüktör oranını hesaplar.
- [ ] (K) Hızı %10 → %25 → %50 → %100 artır, her kademede 10 kez git-gel yap; adım kaçırma ve ses kontrolü.
- [ ] (K) 15 dakika tutma testi: motor ve sürücü sıcaklığını not et. Motor 80 °C'yi veya baskı parçanın yumuşama sınırını (PLA ~55 °C) aşmamalı; aşarsa Vref düşür veya soğut.
- [ ] (K) Dead-man: jog basılıyken USB'yi çek, motor durmalı.
- **Bitti ölçütü:** oran hatası 1°'den az, 10 git-gel sonunda başlangıca dönüyor.

**Aşama 5: Üç eksenli kol** (24 V anahtarı elinin altında, kol çevresi boş)

- [ ] (K) Kolu topla, tabanı masaya sabitle, kabloları tam dönüş aralığında gerilmeyecek şekilde bağla.
- [ ] (K) Kolu dik duruşa getir, home al. Ekrandaki poz gerçek kolla aynı olmalı.
- [ ] (K) Her eklemin gerçek sınırını düşük hızda bul; Kalibrasyon sayfası 3. adımında "Buradayı kaydet" ile işaretle (5° pay otomatik düşülür). (C) Limitleri firmware ve HMI'da güncelle.
- [ ] (K) E-STOP'ta kolun kayıp kaymadığına bak (24 V kesilince tork yok). Kayıyorsa destek veya fren gerekir.
- [ ] (K) Sırayla dene: eklem jog → MoveJ → XYZ jog → MoveL. Önce %10, sonra %25.
- [ ] (K) Yük testi: boş → 100 g → 200 g, kol yatay. J2 adım kaçırırsa Vref artır (en fazla 1.2 A RMS ≈ 1.7 V) veya hızı düşür.
- [ ] (K) 30 dakikalık döngü programı çalıştır, CSV kaydını ilet. (C) Kayda göre hız ve ivmeyi ayarla (Kayıt sayfası hız/ivme/tork grafiklerini verir).
- **Bitti ölçütü:** 30 dakikalık döngüden sonra uç başlangıç işaretine 2 mm'den yakın dönüyor.

**Aşama 6: Kalibrasyon**

- [ ] (K) Tekrarlanabilirlik: aynı noktaya 10 kez git, sapmayı ölç.
- [ ] (K) Dişli boşluğu: aynı noktaya iki yönden yaklaş, farkı ölç (her eklem için).
- [ ] (C) Firmware'e dişli boşluğu telafisi.
- [ ] (K) Bilinen 8–10 noktaya götürüp gerçek XYZ'yi ölç ve Kalibrasyon sayfası 5. adımına gir; sihirbaz `h1`, `l2`, `l3` ve yanal ofseti bu noktalara oturtup ayara yazar. (C) Eklem sıfırlarını da gerekiyorsa uydur.
- [ ] (K) MoveL ile 100 mm çizgi çizdir, sapmayı cetvelle ölç.
- [ ] (C) Gerçek parçaları (STL) 3B görünüme giydir; parçaları (K) ZERO pozunda dışa aktarır.
- **Bitti ölçütü:** mutlak hata 5 mm, tekrarlanabilirlik 1 mm altında.

**Aşama 7: Bilek ve gripper** (prototip 2)

- [ ] (K) Eksen sayısını kesinleştir (Açık konular 1) ve bilek mekaniğini tasarla.
- [ ] (K) XL4016'yı 5.5 V'a ayarla; ayrı 3 A sigorta, çıkışta ≥1000 µF, besleme E-STOP'tan geçer.
- [x] (C) Firmware: J4 servo çıkışı (GPIO23, fw0.13'ten önce GPIO16), hız sınırlı hareket, E-STOP'ta tutarak duruş (fw0.12). Gripper servosu (GPIO32, önce GPIO22) fw0.11'de hazır.
- [x] (C) Firmware: J5 (GPIO17) ve J6 (GPIO4, fw0.17; önce GPIO5), `esp32dev-6eksen` profili (fw0.16).
- [x] (C) Kinematik: bilek eksenleri, uç yönelimi, 6 eksen poz IK (`ik_pose`, v1.13.0).
- [ ] (C) HMI: program adımına J5/J6 ve Kartezyen poz (konum + takım yönü) noktası; Ayarlar'da J5/J6 orta darbe ve sınır kartı.
- [x] J6 sinyali için kart v0.4'e servo başlığı (GPIO4, SERVO4).
- [ ] (K) Üç MG996R için servo hattında ≥5 A.
- [x] (C) HMI: J4 kartı, ayarı, 3B J4 yuvası ve sade gripper (v1.10.0). (Gripper aç/kapat ve program adımı `GRIPPER` fw0.11'de hazır.)
- [x] (C) HMI: program adımına J4 açısı (`J4` adımı, şema v4).
- [x] (K) Gripper geldi: MG90S servo, 40° açık / 180° kapalı ölçüldü (16 Aralık); firmware ve arayüz uyarlandı.
- [ ] (C) Pick-and-place: nokta tipleri `1 = tut`, `2 = ara nokta`, `3 = bırak`; yaklaşma ve uzaklaşma mesafesi. Bağlantı kabloyla, Wi-Fi yok.
- **Bitti ölçütü:** bir parçayı 20 kez arka arkaya alıp bırakıyor.

**Aşama 8: Yazılım iyileştirme** (donanımı beklemez, öncelik sırasıyla)

- [ ] (C) Uzun süreli kararlılık testi (8–12 saat MOCK).
- [x] (C) Program editöründe geri al/yinele.
- [x] (C) Seçili adım düzenlenirken 3B önizlemede anlık hayalet kol ve yol (v1.16.0).
- [x] (C) Windows kurulum paketi (Inno Setup; derlemesi Windows'ta yapılır).
- [x] (C) Yörünge ve kinematik: S-curve profil, köşe geçişi (blend), erişim/tekillik denetimi, çalışma hacmi.
- [x] (C) Kayıt/analiz/dijital ikiz: telemetri kaydını oynatma, hız-ivme-tork grafikleri, çarpışma önizlemesi.
- [x] (C) Arayüzden ESP32'ye firmware yükleme (esptool, profil seçimi, CI'da birleşik .bin üretimi).
- [ ] (C) Binary protokol + CRC16 (şu an satır tabanlı ASCII; hatalı satır sorunu görülürse öne alınır).
- [ ] (C) Ters kinematik ESP32'de (yalnızca HMI'sız çalışma istenirse).
- [x] (C) Pin kılavuzu, ilk enerji sırası ve sorun giderme: uygulama içi yardım (F1).
- [x] (C) Kalibrasyon sihirbazı (Kalibrasyon sayfası).
- [x] (C) Sürüm notları ve otomatik derleme (GitHub Actions).
- [x] (C) Otomatik güncelleme: main'e giren her değişiklik uygulamaya kendiliğinden gelir.
- [x] (K) Joystick kullanılacak mı? Hayır, 17 Ara 2026'da söküldü (fw0.13); GPIO32 gripper'a verildi.
- [ ] (K) Lisans seç.

## Mekanik

| Özellik | Değer |
|---|---|
| Tam açık kol boyu | 450 mm |
| Eksen sayısı (hedef) | 6 |
| Gövde | Silindirik eklem muhafazaları, boru linkler, delikli taban |
| CAD | SolidWorks (ayrı parçalar + Mate), Fusion 360, CadQuery |
| Redüktör | [MakerWorld 95265 "robot-actuators"](https://makerworld.com/tr/models/95265-robot-actuators), **büyük boy (20 hatve helisel dişli, ~86 mm çap, yüksek torklu NEMA17 için)**, compound planetary, 38.4:1, entegre BB (6 mm) dönme yatağı |
| Redüktör pimi | M4x14 (M4x16 yerine) |
| Yağlama | Dikiş makinesi yağı |
| Eklem toplam oranı | 38.4:1 (üç boyun oranı da aynı; kaynak: MakerWorld açıklaması) |
| Omuz | ~44:1 değerlendiriliyor |

Eski redüktör notu (MakerWorld 2965474, sikloidal 15:1) geçersiz; 95265 kullanılıyor.

### Eklem yerleşimi

Servoların eklemlere dağılımı **öneri** ve prototip 1 dışında.

```mermaid
flowchart BT
    T["Taban: ESP32, güç, sürücüler"] --> J1["J1 Taban dönüşü<br/>NEMA17"]
    J1 --> J2["J2 Omuz<br/>NEMA17"]
    J2 --> J3["J3 Dirsek<br/>NEMA17"]
    J3 -.-> J4["J4 Bilek dönme<br/>MG996R (GPIO23)"]
    J4 -.-> J5["J5 Bilek eğilme<br/>MG996R (GPIO17)"]
    J5 -.-> J6["J6 Uç dönme<br/>MG996R (GPIO4)"]
    J6 -.-> G["Gripper<br/>MG90S (GPIO32)"]
```

### Taban dişlisi (geçersiz)

m1.5, 14/45 dişli ek taban kademesi **kullanılmıyor**: J1, J2 ve J3 doğrudan 38.4:1 redüktörle döner. Rulman: 6902 (15 x 28 x 7 mm).

### STEP analizi (montaj dosyası, tasarım bitince yeniden doğrulanacak)

- 133 parça, hacim 1,963,939 mm³ (SolidWorks ile eşleşti). SolidWorks kütlesi 2472 g, ancak bazı parçalar tam dolu ve çark/motor ağırlıkları gerçeği yansıtmıyor; kütle verisi güvenilmez.
- Eksenler: J1 dikey (X −58, Y 10). J2 X ekseni (Y 12.6, Z 162.8). J3 X ekseni (Y −200.3, Z 285.4).
- Taban→omuz 163 mm, J2→J3 ≈ 246 mm (yanal ofset ~50 mm var). **17 Aralık'ta `Montaj1.STEP`'ten yeniden ölçüldü** (dişli göbeklerinin r44 silindirleri, ön kol borusu r22.5, MG996R spline r3; `mechanical/step_to_meshes.py`): taban alt yüzü→J2 **162.8**, J2→J3 eksenleri arası **248.2**, J3→J4 korna yüzü **256.5**, uç hattının yanal kaçıklığı **40.9 mm**. Montajda kol J2 63.1°, J3 65.7° bükülü duruyor; J2 ve J3 eksenleri arasında 0.75° paralellik hatası var (montaj kısıtı eksik, önemsiz).
- Parça grupları: taban (`alt taban vida delikli`, `alt çevre güncel`, `alt üst kapak`, J1 motoru), J1 gövdesi (`omuz alt taban`, `2`, J2 motoru), üst kol (`omuzkol`, `1.33`, `3`, J3 motoru), ön kol (ikinci `omuzkol`, `1.33`, `123123` J4 yuvası, MG996R). Üst kol ve ön kol aynı `omuzkol` parçası.
- Tork tahmini (varsayımlar: J3 motoru 280 g, bilek+gripper 188 g @150 mm, yük 200 g @250 mm, ~%50 dolgu): J2 ≈ 3.4 N·m, J3 ≈ 0.86 N·m. 17HS4401 pratik kullanılabilir ~5–8 N·m kabul edilirse J2 payı 1.2–2.3×, yani sınırda.
- Öneri: omuzdaki iki 348 cm³ link parçasını içi boş yap, J3 motorunu omuza yaklaştır, yükü düşür.

## Elektronik

Prototip 1: 3 step eksen, enkoder (AS5600) kullanılmayacak, limit switch ilk baskıda yok.

### Blok diyagramı (prototip 1, öneri)

![Prototip 1 blok diyagramı](electronics/blok_diyagrami.svg)

- Motor 24 V hattı E-STOP butonunun 1. kontağından geçer; ESP32 beslemesi geçmez, böylece basınca bağlantı ve alarm bilgisi korunur. 2. kontak GPIO34'e gider (dış pull-up 3V3'e; fw0.17'den önce GPIO4).
- ESP32, HMI kullanılırken USB'den beslenir. USB ile LM2596 aynı anda beslemesin: USB takılıyken **JP1 sökülü** (bazı kartlarda koruma diyodu yok).
- TMC2209: `MS1`, `MS2`, `PDN` → VIO (3.3 V). PDN yüksek: dururken akım düşürme kapalı, tutma torku korunur (motor daha çok ısınır).
- **Öneri (cızırtı/ısınma görülürse):** `PDN`'i GND'ye bağla. Sürücü dururken akımı kendisi yarının biraz üstüne indirir, duruş ısısı üçte birin altına düşer; üç eklem de tutmaya devam eder (38.4:1 redüktör tutma torkunu çarpar). UART'a geçilirse aynı pin UART olur ve akım firmware'den ayarlanır. Bu değişiklik yapılana kadar akım test yazılımı yalnızca J1'i boşta bırakır.
- Her `EN` hattına ayrı 10 kΩ pull-up (3V3): ESP32 açılırken sürücüler kapalı kalır (J2'nin STEP'i GPIO14 açılışta PWM verir).
- Önce 24 V, sonra HMI'dan **Motorları aç**. VIO varken VM yoksa sürücüler etkinleştirilmemeli.
- Vref başlangıcı ~1.1 V ≈ 0.8 A RMS (`Vref = Irms × 1.41`, 0.11 Ω sense dirençli modül; kendi modülündeki direnci kontrol et). Modül için pratik üst sınır 1.2 A RMS.
- Motor tel renkleri satıcıya göre değişir: bobin çiftlerini multimetreyle bul (çift arası ~1.5 Ω).

### Kontrol kartı PCB v0.4

`electronics/robot-kart/` (KiCad 10, `robot-kart.kicad_pro`; şema `robot-kart-sema.pdf`, üretim dosyası `robot-kart-gerber-v0.4.zip`, parçalar `MALZEME.md`, montaj `LEHIMLEME.md`). 100 × 100 mm, 2 katman, elle lehim (0805, SMB, THT), 4 × M3 delik (92 × 92 mm). ERC ve DRC temiz; **üretilmedi, denenmedi**.

![Kontrol kartı](electronics/robot-kart/robot-kart-ust.png)

- ESP32 38 pin WROOM-32 (sıra aralığı 22,86 veya 25,4 mm; WROVER olmaz) ve 3 × TMC2209 dişi header üzerinde; TMC'ler tek UART hattında (adres 0, 1, 2).
- 24 V girişte sigorta (F1 5 A), ters bağlantı ve ani gerilim koruması. E-STOP'un 1. kontağı motorların ve XL4016'nın 24 V'unu keser, ESP32 açık kalır.
- XL4016 (servo) ve LM2596 (ESP32) kart dışında, klemensle bağlı. JP1 yalnız ESP32'nin 5 V'unu keser; USB takılıyken çıkarılır.
- Servo sinyali 3,3 V: 330 Ω seri, 10k pull-down. Limit ve E-STOP girişleri: 4k7 pull-up, 1k + 100 nF filtre.
- `tools/` betikleri şemayı ve kartı üretir; yeniden çalıştırılırsa KiCad'de elle yapılan değişiklikleri siler. `tools/power.py` besleme yollarının gerilim kaybını hesaplar.

| Klemens | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| J1 | 24 V + | GND | E-STOP 1. NC kontak | E-STOP 1. NC kontak |
| J2 LM2596 | IN+ | IN- | OUT- | OUT+ |
| J3 XL4016 | IN+ | IN- | OUT- | OUT+ |

E-STOP'un 2. NC kontağı J13'e bağlanır. 1. kontak motor ve servo akımının tamamını taşır: en az 24 V DC 5 A (DC-13), değilse araya röle.

| Sinyal | Kart v0.4 | Firmware fw0.17 |
|---|---|---|
| STEP 1 / 2 / 3 | 25 / 14 / 18 | aynı |
| DIR 1 / 2 / 3 | 26 / 13 / 19 | aynı |
| EN 1 / 2 / 3 | 27 / 33 / 21 | aynı |
| J4 servo / gripper | 23 / 32 | aynı |
| J5 servo | 17 | aynı (`esp32dev-6eksen`, fw0.16) |
| J6 servo | 4 | aynı (`esp32dev-6eksen`) |
| E-STOP | 34 | aynı (`esp32dev-estop`) |
| TMC UART TX / RX | 16 / 22 | kod yok |
| Limit 1 / 2 / 3 | 36 / 35 / 39 | kod yok |

Servo başlıkları (kart yazısı → eksen): SERVO1 → J4, SERVO2 → gripper, SERVO3 → J5, SERVO4 → J6. v0.3'ten farklar ve sipariş öncesi kontrol: `electronics/robot-kart/V0.4.md`. Üç MG996R kalkışta ~7 A çekebilir: XL4016 soğutuculu, F3 T6.3A sık atarsa T8A.

İlk enerji: ESP32, sürücü ve servolar takılı değilken, JP1 ve F3 çıkıkken LM2596'yı 5,0 V'a, XL4016'yı 5,0-5,5 V'a ayarla.

Kalanlar:

- [ ] Firmware: TMC2209 UART kodu. `MS1`/`MS2` bu kartta UART adresidir; UART'sız sürücüler 1/8, 1/32 ve 1/64 mikroadımda çalışır, firmware ise 1/16 bekler (yanlış mesafe). E-STOP VM'yi kestiği için ayar, buton bırakılınca yeniden yazılmalı.
- [ ] Üretimden önce TMC2209 modelini ve pin sırasını, alınacak ESP32'nin pin sırasını doğrula.

### Malzeme listesi (BOM, prototip 1, öneri)

**Elde olanlar**

| Parça | Adet | Not |
|---|---|---|
| ESP32 DevKit | 1 | fw0.11 |
| TMC2209 modül | 3 | STEP/DIR modu, UART yok |
| NEMA17 17HS4401 | 3 | 1.7 A, ~1.5 Ω |
| 24 V 5 A kaynak | 1 | Çıkışı **DC** olmalı (AC trafo doğrultulunca ~34 V verir, TMC2209 yanar) |
| LM2596 modül | 1 | 5.0 V, ESP32 için |
| XL4016 modül | 1 | 5.5 V, servolar için, **prototip 1 dışı** |
| MG996R x2, MG90S x1 | 3 | Alındı/planlı, **prototip 1 dışı** |

**Alınacak: zorunlu**

| Ref | Parça | Özellik | Adet |
|---|---|---|---|
| F1 | Sigorta + yuva | 5x20 mm cam, **3 A gecikmeli (T)**; 2 yedek al | 1 + 2 |
| S1 | E-STOP mantar buton | 22 mm, kilitli, **2 NC** (veya 2 adet 1 NC blok); kontak 24 V DC'de ≥2.5 A (DC-13) | 1 |
| C1–C3 | Elektrolitik kapasitör | 100 µF, 35 V veya 50 V, düşük ESR | 3 |
| R1–R3 | Direnç | 10 kΩ, 1/4 W | 3 |
| JP1 | 2 pin header + jumper | 2.54 mm | 1 |
| HS1–HS3 | Sürücü soğutucusu | Modüle uygun, ısı bandıyla (çoğu modülle gelir) | 3 |
| X1, X2 | Klemens | 24 V ana ve 24 V motor dağıtımı, ≥5 A, 4 yollu | 2 |
| X3 | Klemens (GND yıldız) | ≥10 A, 6 yollu | 1 |
| PCB1 | Delikli plaket + dişi header | 9x15 cm; TMC için 6x 1x8, ESP32 için kartına uygun (2x 1x15 veya 1x19) | 1 takım |
| W | Kablo | Aşağıdaki kesit tablosu | — |

**Alınacak: önerilen**

| Parça | Özellik | Adet |
|---|---|---|
| Fan | 24 V, 40x40 mm, sürücülerin üstüne | 1 |
| Kilitli konnektör | 4 pin, ≥3 A, motor kablosu kol içi bağlantısı | 3 |
| Kablo yüksüğü, makaron, spiral | Kablo uçları ve kol içi koruma | 1 takım |
| Röle (yalnızca S1'in DC değeri yoksa) | 24 V bobin, kontak ≥5 A 30 V DC, bobine ters 1N4007 | 1 |

Röle kullanılırsa: X1 → S1 kontak 1 → bobin → GND; motor 24 V'u rölenin NO kontağından geçer. Buton basılınca veya kablo kopunca röle bırakır.

**Akım bütçesi (24 V tarafı, tahmin)**

| Yük | 0.8 A RMS ayarda | 1.2 A RMS ayarda |
|---|---|---|
| 3 motor + sürücü | ~0.6 A | ~1.0 A |
| ESP32 (LM2596 üzerinden) | ~0.15 A | ~0.15 A |
| **Toplam** | **~0.8 A** | **~1.2 A** |
| Servolar kilitlenirse (sonra, ayrı 3 A sigorta) | +1.5 A | +1.5 A |

Sürücü akımı düşürdüğü için kaynaktan çekilen akım motor faz akımından azdır. 5 A kaynak yeterli; F1 bu yüzden 3 A (5 A sigorta, 5 A'lik kaynakla arızada zamanında atmayabilir).

### Bağlantı tablosu (prototip 1, öneri)

Kablo kesitleri:

| Hat | Kesit | Renk |
|---|---|---|
| 24 V ve GND ana hat | 0.75 mm² (18 AWG) | Kırmızı / siyah |
| Sürücü VM ve GND, LM2596 giriş/çıkış | 0.5 mm² (20 AWG) | Kırmızı / siyah, 5 V turuncu |
| Motor (4 damar, esnek) | 0.34 mm² (22 AWG) | Bobin çifti kendi arasında bükülü |
| STEP, DIR, EN, 3.3 V, GPIO34 | 0.14–0.25 mm² (26–24 AWG) | Serbest; kart üstünde en fazla 20 cm |

**Güç**

| No | Nereden | Nereye | Kesit |
|---|---|---|---|
| P1 | Kaynak +24 V | F1 giriş | 0.75 |
| P2 | F1 çıkış | X1 | 0.75 |
| P3 | X1 | S1 kontak 1 (NC) giriş | 0.75 |
| P4 | S1 kontak 1 çıkış | X2 (24 V motor) | 0.75 |
| P5, P6, P7 | X2 | J1, J2, J3 sürücü **VM** (her birine ayrı kablo) | 0.5 |
| P8 | X1 | LM2596 IN+ | 0.5 |
| P9 | LM2596 OUT+ (5.0 V) | JP1 → ESP32 **VIN / 5V** | 0.5 |
| G1 | Kaynak −V | X3 (GND yıldız) | 0.75 |
| G2, G3, G4 | X3 | J1, J2, J3 sürücü **GND** (VM yanındaki) | 0.5 |
| G5 | X3 | LM2596 IN− (OUT− ile ortak) | 0.5 |
| G6 | X3 | ESP32 **GND** | 0.5 |

C1–C3 her sürücünün VM ve GND pinine en fazla 2–3 cm mesafede; artı uç VM'de. G6 her zaman takılı olmalı, yalnızca USB ile beslerken bile.

**Sürücü sinyalleri**

| Sürücü pini | J1 | J2 | J3 |
|---|---|---|---|
| STEP | GPIO25 | GPIO14 | GPIO18 |
| DIR | GPIO26 | GPIO13 | GPIO19 |
| EN | GPIO27 | GPIO33 | GPIO21 |
| VIO | ESP32 3V3 | 3V3 | 3V3 |
| MS1, MS2 | 3V3 | 3V3 | 3V3 |
| PDN (UART) | 3V3 | 3V3 | 3V3 |
| GND (mantık tarafı) | ESP32 GND | ESP32 GND | ESP32 GND |
| A1, A2 | Motor 1. bobin | Motor 1. bobin | Motor 1. bobin |
| B1, B2 | Motor 2. bobin | Motor 2. bobin | Motor 2. bobin |

VIO kesinlikle 3.3 V, 5 V değil. Pin sırası üreticiye göre değişir: modülün üzerindeki yazıya bak, sıraya güvenme. Bazı modüllerde bobin uçları `1A 1B 2A 2B` yazar; `1A–1B` bir bobin, `2A–2B` diğer bobindir.

**Diğer**

| No | Nereden | Nereye |
|---|---|---|
| K1 | ESP32 GPIO34 (+ 10 kΩ pull-up 3V3'e) | S1 kontak 2 (NC) |
| K2 | S1 kontak 2 diğer uç | ESP32 GND |
| K3 | ESP32 3V3 | R1, R2, R3 (10 kΩ) → EN hatları (GPIO27, GPIO33, GPIO21) |
| K5 | J4 servo sinyali / gripper servo sinyali | GPIO23 / GPIO32 (servo beslemesi ayrı 5 V, GND ortak) |
| K6 | J5 / J6 servo sinyali | GPIO17 / GPIO4 (`esp32dev-6eksen`) |
| K4 | PC | ESP32 USB (veri destekli kablo) |

**Motor kablo boyları (tahmin, montajda ölç):** J1 ~0.5 m, J2 ~0.8 m, J3 ~1.2 m. J1 ±170° döndüğü için tabanda gevşek bir halka bırak.

**İlk enerji sırası:** motorlar takılı değil → JP1 sökülü → 24 V aç → X1, X2 ve LM2596 çıkışını ölç → 24 V kapat → USB tak → Aşama 3.

### Pin haritası (kullanıcının kablolaması, ESP32 DevKit; kaynak: `firmware/src/config.h`)

| Sinyal | GPIO |
|---|---|
| J1 STEP / DIR / EN | 25 / 26 / 27 |
| J2 STEP / DIR / EN | 14 / 13 / 33 |
| J3 STEP / DIR / EN | 18 / 19 / 21 |
| Sürücü EN | her sürücüye ayrı, aktif LOW |
| Donanım E-Stop (NC → GND, dış pull-up 3V3'e) | 34 (şimdilik kapalı; fw0.17'den önce 4) |

**J4 bilek servosu (MG996R) sinyali = 23**, **gripper servo sinyali = 32** (fw0.13; kartta GPIO16/22 yok, joystick söküldü); ikisi de yalnız `esp32dev-gripper` ve `esp32dev-6eksen` profillerinde sürülür. **J5 = 17**, **J6 = 4** (fw0.17; kart v0.3'te J6 başlığı yok, v0.4'te eklenecek) yalnız `esp32dev-6eksen` profilinde.

Aynı pin haritası ve aşağıdaki ilk enerji sırası **uygulama içinde F1 → "Pin ve kablolama"** altında da
durur; `hmi/tests/test_report.py` yardımdaki pinlerin `firmware/src/config.h` ile aynı kaldığını denetler,
böylece iki yer birbirinden kaymaz.

### Değişmez kablolama kuralları

- TMC2209 `VIO`, `MS1`, `MS2`, `PDN` → **3.3 V**. 5 V sürücüyü bozar.
- Motor 24 V hattı E-STOP butonunun 1. kontağından geçer; ESP32 beslemesi geçmez.
- USB takılıyken LM2596 çıkışı ESP32'ye bağlı olmasın: **JP1 sökülü**.
- Her sürücünün VM–GND arasına 2–3 cm mesafede 100 µF (35 V+) kapasitör.
- Tüm GND'ler tek yıldız noktasında (X3) birleşir; ESP32 GND her zaman takılı.

### İlk enerji verme sırası (adım adım)

1. Motor fişleri **takılı değil**, JP1 **sökülü**, E-STOP butonu **basılı**.
2. Enerjisiz multimetre kontrolü: 24 V–GND, 5 V–GND, 3.3 V–GND arasında kısa devre yok; tüm GND'ler
   birbirine bağlı (≈0 Ω).
3. 24 V'u aç. X1'de 24 V var; E-STOP basılı olduğu için X2'de **0 V** olmalı.
4. LM2596'yı yüksüz **5.00 V**'a ayarla (ESP32'ye bağlı değilken).
5. E-STOP'u bırak: X2'de 24 V görünmeli. Tekrar bas: 0 V'a inmeli. (Aşama 2 bitti ölçütü.)
6. 24 V'u kapat, USB'yi tak. Seri ekranda (115200) `BOOT robot-kol fw0.6` görünmeli.
7. EN pinini ölç: açılışta ~3.3 V, **Motorları aç** sonrası ~0 V, kapat sonrası ~3.3 V.
8. Sürücü Vref'lerini ~1.1 V'a ayarla (0.11 Ω sense dirençli modülde ≈0.8 A RMS).
9. Enerjiyi kes, bobin çiftlerini ölç (çift arası ~1.5 Ω) ve motorları tak → Aşama 4.

### Adım hesabı (200 adım/tur, 38.4:1)

| Mikroadım | MS1 / MS2 | Adım/derece |
|---|---|---|
| 1/8 | GND / GND | 170.667 |
| 1/16 (firmware'de kullanılan) | VIO / VIO | 341.333 |

### Güç notları (öneri)

- Motor kablosunu enerji altındayken söküp takma.
- MG996R kalkış akımı yüksek; servo hattını ESP32 beslemesinden ayrı filtrele (servolar eklenince).

## Firmware (ESP32)

PlatformIO, Arduino framework, FastAccelStepper **0.33.5 veya üstü** (yörünge yürütmesi `moveTimed()` kullanır; bu API 0.32.0'da geldi, daha eski sürümle ESP32'de derlenmez). **Durum: masaüstü simülasyon ve uçtan uca testler geçiyor; ESP32 derlemesi (`pio run`) ve donanım hiç denenmedi — ilk `pio run` kütüphaneyi ağdan indirir.** Pinler ve limitler öneri.

RAM/Flash kullanımı için eski not (%13 / %23) fw0.4 dönemine aittir; fw0.7 ile yeniden ölçülmedi.

### Derleme profilleri (`platformio.ini`)

Hangi profili yükleyeceğin donanımın hazırlık aşamasına bağlıdır; **kaynak dosyada değer değiştirmek gerekmez**.

| Komut | Ne zaman |
|---|---|
| `pio run -t upload` | Varsayılan (`esp32dev`): fiziksel E-STOP butonu bağlı değil |
| `pio run -e esp32dev-estop -t upload` | E-STOP butonu GPIO34'e (dış pull-up ile) bağlandıktan sonra (Aşama 3) |
| `pio run -e esp32dev-akim-test -t upload` | **Akım test yazılımı:** varsayılanla aynı, boşta kalan J1'in sürücüsü 2 s sonra bırakılır (duruşta cızırtı/ısınma denemesi) |
| `pio run -e esp32dev-gripper -t upload` | **Bilek ve gripper:** varsayılanla aynı, ek olarak J4 servosu (GPIO23) ve servo gripper (GPIO32) sürülür (aşağıda "Gripper" ve "J4") |
| `pio run -e esp32dev-6eksen -t upload` | **6 eksen bilek:** bilek ve gripper profiline ek olarak bilek modülü J5 (GPIO17) ve J6 (GPIO4) servoları (aşağıda "Bilek modülü") |
| `pio device monitor` | Seri ekran, 115200 |

Buton bağlı değilken E-STOP profilini yüklemek sürekli alarm verir (açık pin = basılı sayılır). Testler profillerin hepsinin uyarısız derlendiğini denetler.

**Platform sürümü sabit:** `platform = espressif32@6.9.0` (Arduino core 2.0.17). Sürümsüz bırakılınca
PlatformIO 9.0.0'ı (Arduino core 4.x) çekiyor ve FastAccelStepper 0.31.4 onunla derlenmiyor
(`QUEUES_MCPWM_PCNT was not declared`). Platformu yükseltmek için önce kütüphaneyi yeni çekirdeği
destekleyen bir sürüme almak gerekir. GitHub Actions altı profili her itmede derleyerek bunu yakalar.

PlatformIO kurmak istemiyorsan aynı profiller **arayüzden** yüklenir: Ayarlar > Firmware yükleme (aşağıda).

### Masaüstü simülasyon ve uçtan uca test

`firmware/test/host/` sahte bir Arduino + FastAccelStepper modeliyle `src/main.cpp`'yi **değiştirmeden** derler. İki kipi var:

- **Toplu kip** — zaman etiketli senaryo dosyası çalıştırır; senaryolar `hmi/tests/test_firmware_sim.py` içinde.
- **Etkileşimli kip (`-i`)** — simülasyon saati duvar saatini takip eder, stdin/stdout seri hat yerine geçer. `hmi/tests/fwsim.py` bunu bir `ITransport` olarak sarar, böylece **gerçek HMI gerçek firmware koduna** bağlanır (`hmi/tests/test_endtoend.py`): MoveJ, MoveL nokta yükleme, XYZ jog, dead-man jog, yazılım ve fiziksel E-STOP, kablo çekme, heartbeat kaybı ve program oynatma gerçek zamanlı sınanır.

Ayrıca `test_endtoend.py` içindeki sözleşme testi, MOCK simülatörün firmware ile aynı komutlara **satır satır aynı yanıtı** verdiğini denetler: MOCK firmware'den kayarsa test kırılır. Derleyici: `pip install ziglang` (veya `CXX`). Etkileşimli kip POSIX ister; Windows'ta o testler atlanır, toplu kip çalışır.

### Davranış

- Açılışta sürücüler kapalı (EN = HIGH), durum `NEEDS_HOME`. Durumlar: `NEEDS_HOME / READY / MOVING (MOVEJ) / JOGGING / FAULT_COMM / FAULT_DRV / ESTOP`.
- Enkoder ve limit switch olmadığı için homing elle: `EN 1` → `JOG` ile bilinen bir poza getir → `ZERO` (dik poz) veya `ZERO j1 j2 j3` (kol şu an bu açılarda, ör. kayıtlı home). Dişli sistemi elle çevrilemiyor.
- `ZERO` öncesi soft limit ve `MOVEJ` devre dışı (konum bilinmiyor). `ZERO` motorlar açık ve kol dururken kabul edilir.
- **Referans kaybı:** `EN 0` (tork yok, kol kayabilir) ve hareket sırasında `ESTOP` (rampasız duruş, adım kaçabilir) referansı siler: `WARN HOME_LOST <sebep>`, yeniden `ZERO` gerekir. Dururken yazılım `ESTOP`'u referansı korur.
- **Fiziksel E-STOP (fw0.6):** buton 24 V'u da kestiği için dururken bile sürücüler kapatılır (`EN` = HIGH) ve referans silinir (`WARN HOME_LOST HW_ESTOP`). Buton bırakılınca kendiliğinden enerji gelmez: `CLEAR` → `EN 1` → home. Basılıyken `CLEAR` reddedilir. Kopuk kablo basılı sayılır.
- **Soft limit:** referanslı jog, limite giden konum hareketidir; rampa limitte tam durur, aşmaz (eski sürüm %100 hızda ~7.5° taşıyordu).
- **Limit yaklaşma bandı (fw0.7):** limitin son `LIMIT_SLOW_DEG` (3°) dilimi içinde jog hızı oranla kısılır (en az %15) ve bir kez `WARN LIMIT_NEAR Jx` gönderilir.
- **Limit aşımı (fw0.7):** konum limiti 1.5° geçerse (adım kaybı, elle zorlama, yanlış `ZERO`) `ALARM SOFT_LIMIT_TRIP Jx`, kontrollü duruş, `FAULT_DRV` ve referans silinir.
- **Hareket gözetimi (fw0.7):** `MOVEJ` beklenen sürenin 2 katı + 1.5 sn içinde bitmezse `ALARM MOTION_TIMEOUT Jx` (motor sıkıştı, bobin kopuk, sürücü enerjisiz). Hareket bittiğinde konum hedeften 1°'den fazla saparsa `ALARM STEP_MISMATCH Jx`. İkisi de tork keserek değil kontrollü duruşla biter; referans silinir.
- **Sürücü DIAG (fw0.7, kapalı):** `DRIVER_DIAG_ENABLED` profili açıkken TMC2209 `DIAG` çıkışı 20 ms HIGH kalırsa `ALARM DRIVER_FAULT Jx` ve sürücüler kapatılır. Pinler bağlanmadı: `config.h` içindeki `DIAG_PINS` yazılmadan profil derlenmez (`static_assert`).
- **Güç kesintisi sonrası (fw0.7):** referans varken son açılar NVS'e yazılır (en sık 5 sn'de bir, 0.5°'den küçük değişimde yazılmaz); hareket/tork sırasında `clean=0` işaretlenir. Açılışta `LAST <clean> j1 j2 j3 homed=<0/1>` satırı gelir, `LAST` komutuyla da sorulur. **Referans kendiliğinden geri gelmez** (enkoder yok): kol kaymadıysa kullanıcı tek tıkla o pozu referans alır. Referans yokken saklı poz üzerine yazılmaz.
- **Boşta sürücü bırakma (fw0.10, yalnız Akım test yazılımı `esp32dev-akim-test`; varsayılanda kapalı):** `IDLE_RELEASE_MASK`'taki eklem (varsayılan yalnız J1) `IDLE_RELEASE_MS` (2 s) hareketsiz kalınca `EN`'i bırakılır: akım ve cızırtı kesilir, tutma torku da. Sonraki hareket komutunda sürücü önce açılır (2 ms), sonra adım verilir. Referans ve `en=1` korunur; `EN 1` hepsini açar. J2/J3'ü maskeye eklemeden önce E-STOP'ta kolun kaymadığını doğrula (Aşama 5), yoksa kol düşer ve referans bozulur. `IDLE_RELEASE_MS=0` (varsayılan) özelliği kapatır.
- Jog ivmesi hız çarpanıyla küçülmez: %25 hızda bırakınca ~1° içinde durur (fw0.13'te ~0.5°). MoveJ hız ve ivmesi çarpanla ölçeklenir.
- **Rampa (fw0.14):** yamuk hız profili + kalkışta ve duruşta S eğrisi. İvme `ACC_RISE_S` = 0.15 sn içinde 0'dan tam değere çıkar, duruşta aynı sürede 0'a iner (FastAccelStepper `setLinearAcceleration`, adım sayısı `a·T²/6`). Her harekete (jog, XYZ jog, MoveJ) uygulanır; MoveL zaten HMI'da S-curve planlanıyor. Arayüzün duruş mesafesi hesabı aynı formülü kullanır (`config.ramp_stop_deg`).
- `MOVEJ` / `JOG` / `ZERO` hareket sürerken `ERR BUSY` döner (önce STOP veya bitmesini bekle).
- Joystick yok (fw0.13'te kaldırıldı, donanım söküldü).
- Jog dead-man: her `JOG` bir TTL verir (varsayılan 150 ms, en fazla 300 ms), yenilenmezse durur.
- Heartbeat: ilk `HB`'den sonra 1500 ms sinyal gelmezse `FAULT_COMM`, kontrollü duruş (tork tutulur). `BYE` ile düzgün ayrılınca watchdog bırakılır. HMI ilk HB'yi BOOT'tan 1.5 sn sonra gönderir (USB hat dengelenme süresi).
- `ESTOP` anında durdurur, alarm kilitli. `CLEAR` olmadan hareket reddedilir. `EN 0` (güç kesme) alarmda da kabul edilir.
- **Yörünge (MoveL, fw0.5):** HMI yolu planlar, noktaların tamamını yükler (`TRAJ` → `TP`… → `TRUN`); firmware başlangıç noktası, limit, hız ve ivmeyi denetleyip öyle başlar. Noktalar arası Hermite, motora `moveTimed` ile 20 ms'lik dilimler (60 ms ileri plan). `STOP` / heartbeat kaybında yol üstünde kalarak 0.5 sn'de durur, referans korunur; `ESTOP` anında keser. Yüklerken gelen başka komut yüklemeyi iptal eder.
- **Kütüphane tuzağı:** FastAccelStepper, `forceStop` sonrası rampa çalışana dek `moveTimed` komutlarını sessizce yok sayar. `TRUN` bu durumda önce 1 mikro adım ileri-geri yapar (`needPrime`).
- XYZ jog (`JOGV`): üç eklem birlikte, ivme hızla orantılı (birlikte durur); biri limitteyse hepsi durur. Referans ister.
- Sayısal olmayan argümanlar (`1O`, `nan`, `inf`) `ERR ARGS`; 95 karakterden uzun satır tamamen atılır (`ERR LINE_TOO_LONG`).
- Limitler (öneri): J1 ±170°, J2 ±90°, J3 ±135°. Azami hız 30/15/20 °/s, ivme 30/15/20 °/s² (fw0.14; önce 60/30/40). HMI `config.py` ile aynı olmalı (test denetler).

### Seri komutlar (satır sonu `\n`)

| Komut | Açıklama |
|---|---|
| `HB` | Heartbeat (yanıt yok), 200 ms'de bir |
| `BYE` | Düzgün ayrılış: kontrollü dur, watchdog ve telemetri kapanır |
| `ESTOP` | Acil durdur, kilitler |
| `STOP` | Kontrollü dur |
| `CLEAR` | Kilitli alarmı temizle |
| `IO` | Dijital girişleri bildir: `IO di=<bitler> n=<sayı> estop=<1/0/-1>` (fw0.18; bit i = `IO_IN_PIN[i]` HIGH; estop -1 = E-STOP profili kapalı) |
| `LAST` | Cihazda saklı son pozu bildir: `LAST <clean> j1 j2 j3 homed=<0/1>` (fw0.7) |
| `EN 0/1` | Sürücüleri kapat/aç (`EN 0` referansı siler) |
| `ZERO` | Kol dik sıfır pozunda: mevcut konum 0°, referans tamam |
| `ZERO j1 j2 j3` | Kol şu an bu açılarda, referans tamam (fw0.4; limit dışı değer `ERR SOFT_LIMIT`) |
| `SPEED p` | Hız çarpanı %10–%100 |
| `JOG j v [ttl]` | j = 1..3, v = -1..1, ttl ms (yanıt yok) |
| `JOGV v1 v2 v3 [ttl]` | Üç eklem birlikte jog (XYZ jog için; yanıt yok) |
| `TRAJ n dt` | Yörünge yüklemeye başla: n = 2..1200 nokta, dt = 20..200 ms |
| `TP i a1 a2 a3` | i. nokta (0'dan sırayla; yanıt yalnızca hatada) |
| `TRUN` | Yüklenen yörüngeyi denetle ve başlat |
| `MOVEJ a1 a2 a3` | Derece hedefi, J1–J3 aynı anda varır |
| `STAT` | Durum satırı |
| `TLM ms` | Periyodik telemetri (0 = kapalı): `T,ms,durum,j1,j2,j3,en,homed,speed`; gripper'lı derlemede sonuna `,grip,gstate`; J4'lü derlemede ayrıca `,j4,j4state` (gripper yoksa `-1,N` önce gelir; j4state `R` serbest / `M` dönüyor / `H` tutuyor) |
| `GRIP p [v]` | Gripper açıklığı %0 (kapalı)–%100 (açık); `v` isteğe bağlı hız 5–400 %/s (yoksa 400); yalnız v < 400 iken kapanışın son %20'sinde en fazla 25 %/s; kilitliyken `ERR LATCHED` (fw0.11) |
| `GRIPHOLD` | Gripper'ı bulunduğu açıklıkta dondur (nesneyi ezmeden tut); serbestse etkisiz |
| `GRIPOFF` | Gripper servosuna darbeyi kes (serbest); kilitliyken de çalışır |
| `GRIPCAL c o` | Kapalı/açık darbe µs (500–2400, fark ≥ 200; ters takılan servo için c > o olabilir). Tutarken de geçer, açıklık % aynı kalır (fw0.15; eskiden `ERR GRIP_ACTIVE`) |
| `J4 a [v]` | J4 bilek açısı (derece, sınır içinde; dışında `ERR SOFT_LIMIT`); `v` isteğe bağlı hız 1–180 °/s (fw0.15), hız çarpanıyla ölçeklenir; kilitliyken `ERR LATCHED` (fw0.12) |
| `JOG 4 v [ttl]` | J4 jog (v = -1..1, yanıt yok); J4 serbestse `ERR J4_RELEASED` (önce `J4 a`) |
| `J4OFF` | J4 servosuna darbeyi kes (serbest); kilitliyken de çalışır |
| `J4CAL c min max` | Orta darbe µs (1200–1800) ve açı sınırları (−90..90, aralık ≥ 10°). Yalnız J4 serbestken, yoksa `ERR J4_ACTIVE` |

Alarm kodları ve kullanıcıya gösterilen Türkçe karşılıkları `hmi/robot_hmi/faults.py` içindedir (tek kaynak): `E101 ESTOP`, `E201 SOFT_LIMIT_TRIP`, `E301 FAULT_COMM_TIMEOUT`, `E302 LINK_LOST`, `E303 DEVICE_RESET`, `E401 STEPPER_INIT`, `E402 DRIVER_FAULT`, `E403 MOTION_TIMEOUT`, `E404 STEP_MISMATCH`, `E501 HMI_FAULT`; uyarılar `W101 POWER_LOSS`, `W201 HOME_LOST`, `W202 LIMIT_NEAR`.

Yanıtlar: `OK <komut>` veya `ERR <sebep>` (`LATCHED`, `NOT_HOMED`, `DISABLED`, `SOFT_LIMIT`, `BUSY`, `JOINT`, `ARGS`, `LINE_TOO_LONG`, `TRAJ_DATA`, `TRAJ_START`, `TRAJ_SPEED`, `NO_GRIPPER`, `GRIP_ACTIVE`, `NO_J4`, `J4_ACTIVE`, `J4_RELEASED`, `UNKNOWN`). Alarmlar `ALARM ...`, uyarılar `WARN ...` satırı.

### Gripper (fw0.11; varsayılan derlemede kapalı)

Parça: **MG90S** servolu kremayer-pinyon gripper. Ölçülen açılar: 40° tam açık, 180° tam kapalı (firmware 175° kullanır). Açı → darbe: 0° = 500 µs, 180° = 2400 µs.

**Donanım gelince:**
1. Servo beslemesini **ayrı 5 V regülatörden** ver, ESP32'nin 5 V'undan değil. GND'ler ortak.
2. Sinyal kablosu **GPIO32**. Başka pin gerekiyorsa: `-DGRIPPER_PIN=..` (boşta, strapping olmayan bir pin).
3. `cd firmware && pio run -e esp32dev-gripper -t upload`, ya da Ayarlar > Firmware yükleme > "Bilek ve gripper". Seri ekranda `BOOT robot-kol fw0.13 gripper-servo j4-servo` görünmeli.
4. Arayüz telemetriden gripper'ı tanır; Kontrol sayfasında **Gripper** kartı çıkar. Açılışta gripper **serbesttir** (darbe yok, servo oynamaz); ilk komutta servo hedefe kendi hızıyla gider.
5. Ayarlar > **Gripper**: tam kapalı ve tam açık **açı** (varsayılan 175° / 40°); karşılık gelen darbe µs olarak yanında görünür. Uçta servo vınlıyorsa açıyı birkaç derece geri al. Ayar cihaza hemen gönderilir (fw0.15; tutarken de). **Aç kapatıyorsa iki açıyı yer değiştirin** (mekanizmanın takılış yönüne bağlı). Kalıcı yapmak için `-DGRIPPER_CLOSED_DEG=.. -DGRIPPER_OPEN_DEG=..`.
6. Hız (`GRIPPER_SPEED_PCT_S`, 400 %/s), yavaş bölge (%20, 25 %/s, yalnız yavaş istenen kapanışta) ve açılar derleme sabitidir; arayüzdeki `config.py` ile aynı kalmalı (test denetler).

**Nesneyi ezmeden tutma:** MG90S'te konum/akım geri bildirimi yok; firmware nesneye değdiğini bilemez. Bu yüzden: (1) program adımının kapanışı hedefe son %20'de 25 %/s'ye yavaşlar (elle Kapat tam hızda); (2) **Tut** düğmesi basılıyken her 75 ms'de "biraz daha kapan" (30 %/s) gönderir, bırakınca `GRIPHOLD` ile o açıklıkta durur; sinyal kesilirse gripper en fazla ~%5 ilerler; (3) programdaki gripper adımı nesnenin genişliğine öğretilir (Tut ile nesneyi kavra, sonra Program > Gripper ya da "Şu anki"). **Kapat** tam kapatır; nesne varken servo zorlanır. Otomatik algılama için donanım gerekir: servo akımını INA219 ya da şönt direnç + ESP32 ADC ile ölçüp akım sıçrayınca durmak.

**Güvenlik:** STOP, E-STOP, `EN 0` ve heartbeat kaybı gripper'ı bulunduğu yerde dondurur; tutulan nesne düşmez. Kilitliyken `GRIP` reddedilir, `GRIPOFF` (Bırak) çalışır. Gripper motor gücüne bağlı değildir: motorlar kapalıyken de açılıp kapanabilir.

**Program:** `GRIPPER` adımı hedef açıklığı gönderir, gripper varıp tutana kadar (± %1) ve 0.3 s oturma süresi bekler; süre aşılırsa program durur. Gripper'sız cihazda gripper adımı olan program başlamaz.

**Step motorlu gripper** gerekirse: `config.h`'da `GRIPPER_STEPPER` için yer ayrıldı (şimdilik derleme durur); `gripper.h`'a sürücü yazılır, protokol ve arayüz aynı kalır.

### J4 bilek servosu (fw0.12; varsayılan derlemede kapalı)

Parça: **MG996R**, ön kolun ucunda gripper'ı ön kol ekseni etrafında döndürür (roll). Eksen ve boylar `Montaj1.STEP`'ten: J3 ekseninden J4 kaplin ucuna 256.5 mm. Açı → darbe: 0° = orta darbe (varsayılan 1500 µs), 2000/180 µs/°.

**Donanım gelince:**
1. Servo beslemesi gripper'la aynı **ayrı 5–6 V regülatörden** (MG996R kalkışta ~2.5 A çekebilir), GND'ler ortak.
2. Sinyal kablosu **GPIO23**. Başka pin: `-DJ4_PIN=..`.
3. Bilek ve gripper profilini yükle (yukarıda). Açılışta J4 **serbesttir**; ilk `J4` komutunda servo hedefe kendi hızıyla gider, sonra 180 °/s ile sınırlanır.
4. Kontrol sayfası > **Jog** kartında **J4 Bilek** satırı: ↺/↻ basılı tut ya da adım (0.1°/1°/5°), altında **J4 0°** ve **J4 bırak**. Ayarlar > **J4 · Bilek**: orta darbe ve min/max açı; J4 serbestken cihaza gönderilir, kalıcı yapmak için `-DJ4_MIN_DEG=.. -DJ4_MAX_DEG=..`.
5. Sıfır: **J4 0°**'ye bas; gripper çeneleri yatay açılmıyorsa Ayarlar'dan orta darbeyi kaydır.

**Güvenlik:** STOP, E-STOP, `EN 0` ve heartbeat kaybı J4'ü bulunduğu açıda **tutar** (yük düşmez). Kilitliyken `J4` reddedilir, `J4OFF` çalışır. Jog dead-man: tik gelmezse durur.

**Kinematik:** uç J4 ekseninin üstünde olduğu için J4 TCP konumunu değiştirmez; kol 3R kalır. `l3` = 256.5 + gripper (taban 42 + çene 35) = **333.5 mm**. 

**Program:** `J4` adımı (Program > **Bilek J4**: bileğin şu anki açısını kaydeder) hedef açıyı gönderir, J4 varıp tutana kadar (± 1°) ve 0.3 s oturma süresi bekler; süre aşılırsa ya da açı Ayarlar'daki sınırın dışındaysa program durur. J4 adımı olan dosya `schema_version` 4 yazılır (eski arayüz reddeder, sessizce atlamaz). J4'süz cihazda program başlamaz.

**3B görünüm:** J4 yuvası silindir, gripper **sade model** (taban 50×32×42 mm, iki çene 35×15×5 mm, en geniş açıklık ~40 mm tahmini); J4 açısıyla döner, açıklık gripper telemetrisinden. Gerçek gripper modeli (MakerWorld) lisans gereği repoya konmadı.

### Bilek modülü (J5, J6; fw0.16, varsayılan derlemede kapalı)

Parça: bilek modülü v3.1 (`robot-kol/bilek-modulu/v3.1`, rulmanlı v4 aynı eksenlerde): J4 kornasına bağlı J5 gövdesinde J5 (eğilme) MG996R'si, J5 kornasına bağlı J6 gövdesinde J6 (dönme) MG996R'si, J6 kornasında uç flanşı. Ölçüler J4 servo çerçevesinde (orijin J4 mili ekseninde servo gövde üstü, z ön kol boyunca dışarı):

| Ölçü | Değer |
|---|---|
| J3 ekseni → J4 servo üstü (ön kol boyunca, `l3`) | 251.1 mm (`Montaj1.STEP`, 22 Ara) |
| J5 ekseni (J4 eksenini keser) | J4 servo üstünden 41.0 mm |
| J6 ekseni (J5 eksenini keser) | J5 ekseni boyunca J4 ekseninden 66.25 mm |
| Flanş yüzü (J5 = 0) | J4 servo üstünden 80.75 mm (v4: 85.75) |
| Gripper (flanş → çene uçları) | 77 mm |
| Sınırlar | J5 ±90°, J6 ±90° (servonun 180°'si; J5 mekanik olarak ±180° çarpmıyor) |

**Kinematik:** J4–J5 ve J5–J6 kesişir, J4 ile J6 kesişmez (66.25 mm): bilek küresel değil, analitik Pieper çözümü yok. Konum J4 ve J5'e bağlıdır, J6 yalnız gripper'ı döndürür. Bilek sabitken (J1–J3 hareketleri) J3 → TCP vektörü ön kol çerçevesinde sabittir; `_eff` bunu eşdeğer 3R boyuna, yanal ofsete ve J3 açı kaymasına çevirir (bilek sıfırken 414.2 mm, 9.2°). Bu yüzden dik duruş (0/0/0) artık tekil değil; kol "düz" J3 ≈ -9.2°'de olur. 6 eksen poz IK (`ik_pose`): hedef konum + takım ekseni (+ isteğe bağlı çene yönü); J5/J6 kesişimi hedeften bilinir, J5 ekseni yönü takım eksenine dik düzlemde taranır ve her açıda J4/J5 kesişimine analitik 3R çözülür, ön kol ekseni ile J5 ekseninin dikliği ikiye bölmeyle sağlanır. Tüm çözümler limit ve zemine göre elenir, başlangıca en yakını döner.

**Pozitif yönler:** üç servo da kendi mili yönünde sağ el kuralıyla (J4 ön kol boyunca, J5 J4 servo y'si, J6 flanştan dışarı). Gerçek servoda yön ters çıkarsa `robot_config.json`'da `wrist` geometrisi aynı kalır, yalnız sıfır/yön ayarı gerekir (Açık konular 8).

**Donanım gelince:**
1. Üç MG996R kalkışta birlikte ~7 A çekebilir: servo hattı en az 5 A'lik ayrı 5–6 V regülatörden, GND ortak.
2. J5 sinyali **GPIO17** (kart v0.3'te başlığı var), J6 **GPIO4** (fw0.17; kart v0.4'te başlık; başka pin `-DJ6_PIN=..`).
3. `pio run -e esp32dev-6eksen -t upload` ya da Ayarlar > Firmware yükleme > "6 eksen bilek". Seri ekranda `BOOT robot-kol fw0.17 gripper-servo j4-servo j56-servo` görünmeli.
4. Kontrol > Jog kartında J5 ve J6 satırları (cihaz J5/J6 bildirince görünür), altında **J5 J6 0°** ve **J5 J6 bırak**. J5/J6 komutları referans ve EN istemez; kol referanslıysa yeni açıda uç zemin payının altına inmez.

**Güvenlik:** J4 ile aynı: STOP, E-STOP, `EN 0` ve heartbeat kaybı bulunduğu açıda tutar; kilitliyken `J5`/`J6` reddedilir, `J5OFF`/`J6OFF` çalışır; jog dead-man.

### Kullanım akışı

```mermaid
flowchart TD
    A["Açılış"] --> B["Jog ile home al"]
    B --> C["Jog"]
    C --> D["Nokta kaydet (MoveJ / MoveL)"]
    D --> C
    C --> E["Programı çalıştır"]
    E --> F["HMI planlar, ESP32 yürütür"]
    F --> C
```

## Windows HMI (prototip 1: J1–J3)

Python 3.10+, PySide6, pyqtgraph, pyserial, numpy. Mimari ve güvenlik kuralları: aşağıdaki "HMI spesifikasyonu".

### Çalıştırma (Windows)

1. [Python 3.10+](https://www.python.org/downloads/) kur ("Add python.exe to PATH" işaretli).
2. Repoyu **ZIP olarak tamamen** indir, `hmi` klasöründeki `run_hmi.bat` dosyasına çift tıkla (tek başına indirilen .bat çalışmaz). İlk çalıştırmada sanal ortam ve bağımlılıklar kurulur.
3. Donanımsız deneme: port listesinden **MOCK** seç, **Bağlan**. Ya da `run_hmi.bat --mock`.

Elle: `cd hmi && python -m venv .venv && .venv\Scripts\pip install -r requirements.txt && .venv\Scripts\python -m robot_hmi`

### Tek dosya .exe (Windows)

`hmi/build_exe.bat` çift tıkla. Sanal ortam, bağımlılıklar ve PyInstaller kurulur, **testler çalışır (geçmezse exe üretilmez)**, `dist\RobotHMI.exe` üretilir (birkaç dakika, ~64 MB, Python gerektirmez, simgeli ve sürüm bilgili). Exe yalnızca Windows'ta derlenir ve repoda tutulmaz.

### Kurulum paketi (setup.exe)

Başka bir bilgisayara kurmak ya da Başlat menüsünde görmek için:

1. [Inno Setup 6](https://jrsoftware.org/isdl.php) kur (ücretsiz, bir kez).
2. `hmi/build_installer.bat` çift tıkla. Testler koşar, exe derlenir, paket üretilir:
   `hmi/installer/Output/RobotHMI-Setup-<sürüm>.exe`.

Paketin davranışı (`hmi/installer/RobotHMI.iss`):

- **Yöneticilik sormaz:** kullanıcı klasörüne kurar (`PrivilegesRequired=lowest`), UAC penceresi çıkmaz.
- Başlat menüsüne iki kısayol: normal ve **MOCK** (`--mock`, robot gerekmez). Masaüstü kısayolu isteğe bağlı.
- Program Ekle/Kaldır'da görünür; `AppId` sabit olduğu için yeni sürüm yan yana kurulmaz, üzerine yükseltir.
- **Kaldırma kullanıcı verisini silmez:** `%APPDATA%\RobotHMI` (programlar, ölçülmüş kinematik ayarları, kayıtlar) için onay sorar, varsayılan cevap "Hayır".
- Sürüm `robot_hmi/config.py` içindeki `APP_VERSION`'dan okunur; iki yerde elle güncellemek gerekmez.

Paket 12 Aralık 2026'da gerçek bir Windows makinesinde uçtan uca denendi: derleme, sessiz kurulum,
uygulamanın MOCK ile açılması, sessiz kaldırma ve kullanıcı verisinin korunması. Çıkan üç hata
düzeltildi (yukarıda "Yapılanlar"da). `hmi/tests/test_installer.py` betiğin repoyla kaymasını
denetler, ama derlemenin kendisini denetlemez: `RobotHMI.iss` değişirse Windows'ta yeniden denenmeli.

Sessiz kaldırmada (`/SILENT`) soru sorulamadığı için kullanıcı verisi **korunur**. Bu davranış
`SuppressibleMsgBox`'ın son argümanına bağlı; düz `MsgBox`'a dönülürse veri silinir (test engelliyor).

### Arayüzden firmware yükleme (Ayarlar > Firmware yükleme)

PlatformIO kurmadan ESP32'ye firmware yazmak için. Yükleme `esptool` ile, **ayrı bir süreçte** yapılır; arayüz donmaz ve **İptal** süreci gerçekten durdurur.

1. Profili seç (`esp32dev` varsayılan; E-STOP profili buton bağlıysa).
2. Portu seç (**Portları tara** listeyi yeniler), **Yükle**, onay penceresini oku.
3. İlerleme çubuğu ve esptool çıktısı kartta görünür. Bitince aynı porta bağlıydıysan bağlantı geri açılır; Olaylar > seri konsolda `BOOT robot-kol fw0.6` satırı görünmeli.

Kart hangi dosyayı yazar:

- Paketle gelen `hmi/robot_hmi/assets/firmware/<profil>.bin` (varsa). Bu dosyalar **repoda tutulmaz** (`.gitignore`); GitHub Actions'taki **Firmware .bin** iş akışının artifact'inden ya da sürüm (release) dosyalarından indirilip bu klasöre konur, exe derlenirken içine gömülür.
- Yoksa **Dosyadan .bin seç…** ile elle verilir.

Dosya **birleşik imajdır**: bootloader (0x1000) + bölüm tablosu (0x8000) + boot_app0 (0xe000) + uygulama (0x10000) tek dosyada, flash'a 0x0'dan yazılır. Üreteci `firmware/tools/merge_bin.py`; yanına `manifest.json` koyar (fw sürümü, boyut, sha256) ve arayüz yüklemeden önce sha256'yı denetler.

Güvenlik: program çalışıyorken veya kol hareket ederken yükleme reddedilir. Yükleme sırasında ESP32 yeniden başlar, **sürücüler kapanır ve kol tork kaybeder** (onay penceresi bunu söyler): kolu destekleyin, 24 V'u kapatın. Pencere kapatılırsa yükleme yarıda kesilmeden önce onay sorulur.

Yükleme başarısız olursa kart sebebini Türkçe yazar: kart bulunamadı (BOOT düğmesini basılı tut), port başka programda, esptool kurulu değil. Gerçek bir ESP32'ye **henüz hiç yüklenmedi**; testler sahte süreçle koşuyor.

### Otomatik güncelleme

Depodaki her değişiklik elle yeniden kurmadan bilgisayara gelir:

1. `main` dalına bir değişiklik girdiğinde GitHub Actions testleri koşar, exe + kurulum paketi üretir ve
   **`dev`** adlı ön-sürümü tazeler. Etiket (`v1.7.0` gibi) atılınca aynı dosyalar kararlı yayın olur.
2. Yayına `latest.json` da yüklenir: sürüm numarası, commit ve her dosyanın **SHA256** özeti.
3. Uygulama açılışta ve çalışırken 5 dakikada bir kontrol eder (`updater.py`, ayrı thread).
   Yeni sürüm varsa paketi indirir, özeti doğrular ve üst barda **Güncelle · v…** düğmesi çıkar.
4. Düğmeye basınca onay sorulur, paket `/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS` ile sessizce
   kurulur ve uygulama yeniden açılır. `%APPDATA%\RobotHMI` (programlar, ayarlar, kayıtlar) korunur.
5. Pakete ESP32 `.bin` imajları da gömülür (`assets/firmware`), yani her güncellemeyle **firmware de
   tazelenir**: Ayarlar > Firmware yükleme kartı dosyayı kendiliğinden bulur, elle kopyalamak gerekmez.

Kurallar:

- **Kurulum robot boştayken yapılır:** bağlantı varken, program çalışırken veya kaydedilmemiş program
  varken düğme uyarı verir, hiçbir şey kurulmaz. İndirme güvenlidir, her zaman arka planda sürer.
- **Özeti olmayan dosya kurulmaz:** `latest.json` yoksa veya SHA256 uyuşmazsa indirilen dosya silinir.
- **Kanal seçimi** (Ayarlar > Güncellemeler): **varsayılan Geliştirme**, yani main'deki son değişiklik
  (sürüm numarası `1.7.0.<derleme>` biçiminde, bu yüzden kararlıdan yeni sayılır). *Kararlı* yalnızca
  etiketli (`v*`) yayınları görür; henüz etiket atılmadığı için o kanalda güncelleme çıkmaz.
  Otomatik kontrol buradan kapatılabilir; "Şimdi kontrol et" elle bakar.
- **Kurulum paketiyle kurulmuş sürüm** kendini yükseltir. Tek dosya (portable) exe çalıştırılıyorsa yeni
  exe indirilir ve uygulama kapanınca küçük bir `.cmd` dosyayı değiştirip uygulamayı yeniden başlatır.
  Kaynaktan (`run_hmi.bat`) çalışırken güncelleme yapılmaz, `git pull` gerekir.
- Ağ hatası sessizdir: yalnızca elle kontrol edilince bildirilir, günlüğe yazılır.

### Gerçek robota bağlanma

1. ESP32'de `firmware/` (fw0.11) yüklü olmalı (115200 baud). fw0.5'ten eski firmware'de MoveL ve XYZ jog çalışmaz, arayüz bildirir.
2. Port listesinden ESP32'nin COM portunu seç, **Bağlan**.
3. **Motorları aç** ile sürücüleri aç (kapatmak referansı siler, onay ister).
4. Homing: jog ile kayıtlı home'a getir, **Kol home'da**. Yeni bir home için istenen poza getir, **Burayı home yap** (referans varken tek tıkla yalnızca kaydeder). Home'u dik duruşa döndürmek: Ayarlar > **Home'u dik duruş yap**. Kontrol sayfasındaki hazırlık rehberi adımları gösterir.
5. Ayarlar'da link boyları ve yanal ofseti ölçülen değerlerle güncelle.
6. **MoveJ** veya Kartezyen hedef ile hareket ver. İlk denemeyi düşük hız çarpanıyla yap (açılışta %25). Jog bırakılınca %25'te ~1°, %100'de ~15° yavaşlayarak durur.

### Arayüz (v1.8)

Sol gezinme çubuğu ile yedi sayfa (`Ctrl+1..7`). Üst bar ve alarm bandı her sayfada görünür.

Kısayollar: `Esc` / `Space` E-STOP (her yerde), `Ctrl+1..7` sayfa, `Ctrl+Z` / `Ctrl+Y` program düzenlemesini geri al / yinele, **`F1` yardım**.

| Bölüm | İşlev |
|---|---|
| Üst bar | Port (açıklamalı) + Bağlan, FSM durum hapı, Motor/Referans/Telemetri LED'leri, hız çarpanı (açılışta **%25**, cihaz onayı gösterilir), **STOP**, **E-STOP** |
| Alarm bandı | Kilitli alarm varken kırmızı şerit + **CLEAR FAULT** |
| Kontrol | 3B ikiz (3B/Ön/Yan/Üst görünüm, **Hacim** = çalışma hacmi kesiti; erişilemeyen hedef kırmızı çarpı; hedef seçilince planlanan yol şeridi), hazırlık rehberi (Bağlan → Motorları aç → Home), jog (Eklem: basılı tut veya 0.1/1/5°; XYZ: basılı tut veya 1/5/20 mm), sürücü (motor, burayı home yap, home'a git, programa ekle, **güç kesintisi sonrası son poza referans al**), hedefe git (MoveJ; Kartezyen hedefe MoveJ veya MoveL, canlı ghost önizleme; **Nesne al**: ölçüsü ve yeri girilen kutuyu önizle, onayla, otomatik al) |
| Program | Teach & Playback: mevcut pozu ekle (MOVE_J veya MOVE_L), WAIT, sırala/sil/düzenle, noktaya git; adım başına **köşe geçişi (blend)**; **Denetle** (kuru planlama: erişim, limit, tekillik, zemin, süre); **Önizle** (kuru koşu: yol 3B'de oynar, çarpışmalar işaretlenir); geri al/yinele (`Ctrl+Z` / `Ctrl+Y`); bir kez / döngü / adım adım; duraklat-devam; JSON kaydet/aç (atomik) |
| İzleme | Eklem açıları grafiği (10/30 sn), TCP, CSV oturum kaydı (ayrı thread) |
| Kayıt | Oturum kaydını aç ve oynat (0.25x–8x, sürükleme), açı / hız / ivme / tork grafiği, kayıttan sürülen 3B ikiz, kayıt özeti (en zorlanan eklem, alarm aralıkları) |
| Olaylar | Aktif alarmlar (öncelik, kod, "neden olabilir" ve "ne yapmalı" satırı), **Alarm kodları** sekmesi, olay geçmişi, seri konsol (komutlar Safety Gate'ten geçer), **Markdown rapor** |
| Kalibrasyon | Altı adımlı sihirbaz: redüktör oranı, eklem limitleri, `l3` ve yanal ofset, çok noktalı uyum, özet ve kayıt |
| Ayarlar | Soldaki menüde beş kategori (Robot · Takım / Gripper · Hareket ve limitler · Sistem · Dosyalar): kinematik model (link boyları, zemin, eklem yön/ofset), hareket (yumuşak MoveJ, S-curve/blend değerleri, çalışma hacmi özeti), **güncellemeler** (kanal, otomatik kontrol, şimdi kontrol et), **firmware yükleme** (profil, port, ilerleme, iptal), tahrik bilgisi, dosya konumları |

Kullanıcı verisi: `%APPDATA%\RobotHMI\` (`robot_config.json`, `calibration.json`, `programs\`,
`recordings\`, `reports\`, `logs\hmi.log`, `hmi.ini`).

**Yardım (F1):** yedi konu — başlarken, güvenlik, pin ve kablolama, kalibrasyon, tahrik ve komutlar,
kısayollar, sorun giderme. Pencere modal değil: yardım açıkken robot sürülebilir ve `Esc` yine E-STOP'tur.

**Markdown rapor:** Olaylar sayfasındaki buton (ve Kalibrasyon sayfasının özeti) sürümü, bağlantı durumunu,
kinematik modeli, kalibrasyon ölçümlerini ve olay geçmişini tek dosyaya yazar:
`%APPDATA%\RobotHMI\reports\rapor_<tarih>.md`. Bir sorunu bildirirken bu dosya gönderilir.

### Güvenlik davranışları (uygulanan)

- **Çalışma modu:** açılışta Manuel. Otomatik'te jog, elle hareket, referans ve program düzenleme kontrol katmanında reddedilir; yalnız program ve Home'a git. Geçiş onaylı, hareket sürerken yok. Otomatik'te seri konsol tanımadığı komutu cihaza göndermez.
- **Roller:** açılışta Operatör. Ayar kaydetme, kalibrasyonu ayara yazma, home pozu, firmware, geri yükleme ve seri konsol Mühendis PIN'i ister; Otomatik'e geçişte ve 10 dk boşta Operatör'e döner.
- **Manuel azaltılmış hız:** Manuel'de uç en çok 250 mm/s (`speedcap.py`): jog oranı, MoveJ (gerekirse kısılmış yörünge) ve bilek servo hızı duruşa göre kısılır.
- **Ayar bütünlüğü:** `robot_config.json` yanında SHA256 özeti; uygulama dışında değişmişse açılışta uyarı. Her kayıt `ayar_gunlugu.csv`'ye yazılır. Program çalışırken referans (ZERO) alınmaz.
- **E-STOP:** `Esc` her zaman, `Space` metin girişi dışında; buton basıldığı anda (bırakmayı beklemez). Program durur → TX kuyruğu temizlenir → 3x `ESTOP` (P0).
- **STOP:** kuyruktaki JOG/MOVEJ'ler iptal edilir, sonra P0 `STOP`; program da durur.
- **Dead-man jog:** Basılıyken 75 ms'de bir `JOG` (TTL 150 ms). Bırakınca, pencere/sayfa odağı kaybında, limit/alarmda `STOP`.
- **Safety Gate:** bağlantı, taze telemetri (0.5 sn), kilitli alarm, motor, referans, hareket sürüyor mu, yazılım limiti, **zemin çarpışması** (MoveJ yolu 1°'lik adımlarla; jog'da duruş mesafesi öngörülür).
- **Heartbeat:** 200 ms'de bir `HB`. Bağlantı kesilirken `STOP` + `BYE` gönderilir, firmware alarma düşmez.
- **Kilitli alarm:** `ESTOP`, `FAULT_COMM`, `FAULT_DRV` (sürücü/motor hatası, limit aşımı), bağlantı kopması, cihaz yeniden başlaması, arayüz iç hatası. Yeniden bağlanmak alarmı silmez; `CLEAR FAULT` gerekir.
- **Hata kodları:** her alarm ve uyarı `faults.py` kataloğundan gelir: numara + Türkçe sebep + "ne yapmalı". Alarm bandı en son alarmı ve çözümünü yazar; Olaylar sayfası her alarmın altına çözüm satırını koyar.
- **Güç kesintisi:** açılışta cihazın `LAST` satırı okunur. Düzgün durmuşsa son poz bilgi olarak gösterilir; hareket sırasında kesilmişse `W101` uyarısı verilir (kol kaymış olabilir). Kilitli alarm açılmaz, çünkü cihaz arızalı değil: yalnızca homing gerekir.
- **Hız:** bağlanınca, cihaz yeniden başlayınca ve telemetrideki hız farklıysa istenen hız yeniden gönderilir.
- **Referans:** `WARN HOME_LOST` ve `BOOT` referansı siler; arayüz yeniden homing ister.
- Yakalanmayan hatalar (UI ve thread'ler) `logs\hmi.log`'a yazılır ve acil duruş gönderilir.

### Kalibrasyon sihirbazı (Kalibrasyon sayfası, Ctrl+6)

Arayüzdeki doğrulanmamış değerleri ölçmek için altı adım. Adımlar bağımsızdır; yalnızca ölçülebilen
adım yapılır, gerisi boş kalır. Ölçüm için bağlantı, açık motor ve alınmış referans gerekir
(MOCK ile akış denenebilir, ama ölçü gerçek robottan gelmelidir).

| Adım | Ne ölçülür | Nasıl | Sonuç nereye yazılır |
|---|---|---|---|
| 1 Hazırlık | — | gereken araçlar ve güvenlik notları | — |
| 2 Redüktör oranı | gerçek oran | eksene 90° ver, çıkışı açıölçerle ölç | rapor (kodda sabit) |
| 3 Eklem limitleri | mekanik sınır | sınıra yaklaş, "Buradayı kaydet"; 5° pay düşülür | rapor (kodda sabit) |
| 4 `l3` ve yanal ofset | ön kol boyu, yanal kaçıklık | dik duruşta uç yüksekliği ve yana kaçıklık | **`robot_config.json`** |
| 5 Çok noktalı uyum | `h1`, `l2`, `l3`, `lateral` | 6–10 pozda gerçek XYZ; Gauss-Newton | **`robot_config.json`** |
| 6 Özet | — | `calibration.json` + Markdown rapor | veri klasörü |

- **Hesap:** `hmi/robot_hmi/calibration.py`, saf numpy. Oran = varsayılan × komut ÷ ölçülen; limit =
  ölçülen sınır ∓ 5°; `l3` = uç yüksekliği − `h1` − `l2`; uyum = sayısal Jacobian'lı sönümlü
  Gauss-Newton (fiziksel sınırların dışına çıkmaz, iyileşme yoksa ilerlemez).
- **Neden hepsi ayar dosyasına yazılmıyor:** redüktör oranı (`GEAR_RATIO`) ve eklem limitleri
  (`MIN_DEG` / `MAX_DEG`, `JOINTS`) firmware ve HMI'da **koda gömülüdür** ve ikisinin aynı olması
  test ile denetlenir. Sihirbaz bunları ölçer ve rapora yazar; kaynağa işlemek ayrı bir adımdır.
- Ölçüm sırasında hız çarpanını %10–%25'te tutun; sihirbazın alt satırı neyin eksik olduğunu söyler
  (bağlantı, motor, referans, alarm).

### Kinematik ve 3B ikiz

- Model: 6 eksen (`kinematics.py`, saf numpy). J1–J3 için FK ve analitik IK, bilek sabitken eşdeğer 3R (yukarıda "Bilek modülü"); `fk6` ve `ik_pose` 6 eksen. z yukarı, q2 dikeyden ölçülür.
- **Yanal ofset** (`lateral`, mm, + = kol ileri bakarken sol): kol düzleminin taban ekseninden kaçıklığı; FK, IK ve Jacobian'da var. Varsayılan **40.9 mm** (`Montaj1.STEP`: uç hattı, yani J4 mili); gerçek kolda Kalibrasyon sihirbazıyla teyit edilmeli.
- **Tekillik:** det J = -L2·L3·sin(q3)·r. |q3| < 5° (kol düz, dik duruş dahil) veya uç taban eksenine < 20 mm iken MoveL ve XYZ jog reddedilir; MoveJ ve eklem jog serbest.
- **MoveL** (`trajectory.py`): mevcut dirsek duruşunu korur, 1 mm'de bir IK + limit + tekillik + zemin denetimi, eklem hız/ivmesine göre hız profili; uç hızı en fazla 100 mm/s (hız çarpanıyla ölçeklenir).
- **S-curve profil:** yamuk hız profili bulunduktan sonra yol parametresi s(t) iki kez hareketli ortalamadan geçer (pencere `ACC_RISE_S` = 150 ms). Filtre s'ye uygulandığı için yol geometrisi değişmez, yalnız zamanlama yumuşar: ivme sürekli olur, jerk ≈ ivme / 150 ms ile sınırlanır. Süre bu yüzden ~0.3 sn uzar.
- **Köşe geçişi (blend):** `plan_cartesian` / `plan_joint` birden çok hedefi tek yolda birleştirir; her ara noktada ikinci derece Bezier ile köşe yuvarlatılır (yarıçap `blend`, en çok komşu parçanın %45'i). Program adımındaki `blend` > 0 ise ardışık **aynı tipteki** adımlar tek `TRAJ` olarak yüklenir ve kol köşede durmaz. Uç, köşeden en çok blend yarıçapı kadar sapar.
- **Yumuşak MoveJ:** Ayarlar'daki seçenek açıkken MoveJ, firmware rampası yerine eklem uzayında S-curve yörünge olarak gönderilir (`plan_joint`).
- **Çalışma hacmi** (`workspace.py`): kol düzleminde (r, z) ızgarası; bir hücre, iki dirsek duruşundan biri eklem limitleri içinde kalıyor ve dirsek+uç zemin payının üstündeyse erişilebilir. Tekillikten uzak alt küme ayrı maskede (MoveL/XYZ jog yalnız orada serbest). Hesap ~7 ms, arayüzde model değişince yenilenir. `check_program` aynı planlayıcılarla programı kuru kuruya yürütür ve sorunlu adımı sebebiyle döner.
- **XYZ jog:** Jacobian ile eklem hızları, çizgiden sapma geri beslemeli; en fazla 60 mm/s.
- Dirsek "yukarı/aşağı" geometrik: dirsek omuz→TCP doğrusunun üstündeyse "yukarı". Seçilen duruş mümkün değilse sessizce diğerine geçmez, sebebini söyler.
- Parametreler: paketle gelen `assets/robot_config.json`, kullanıcı ayarı `%APPDATA%\RobotHMI\robot_config.json` (öncelikli, şema doğrulamalı): `h1` 162.8, `a1` 0, `lateral` 40.9, `l2` 248.2, `l3` 333.5 (`Montaj1.STEP` + gripper ölçüleri, gerçek kolda doğrulanmalı), `design_rev` 2 (daha eski ayarda kalan eski varsayılan boylar yüklenirken tasarım değerine çevrilir), `floor_z` 0, `clearance` 20, eklem başına `sign` / `offset_deg`.
- **Yasak bölge (keep-out) kutuları** (`collision.py`): `robot_config.json` içinde isteğe bağlı `obstacles` listesi, eksen hizalı kutular. Kol üç kapsül: taban kolonu (yarıçap 55 mm), üst kol ve ön kol (30 mm) — bu kalınlıklar **yazılım tercihi**, tasarım bitince ölçülecek. Örnek:

```json
"obstacles": [
  { "name": "masa", "lo": [-400, -400, -60], "hi": [400, 400, 120], "margin": 15 }
]
```

- **Çarpışma önizlemesi:** `program_preview` programın bütün yolunu üretir (en çok 4000 nokta), her noktayı yasak bölge ve kendi kendine çarpışmaya karşı denetler, 3B ikiz bunu şerit + kırmızı noktalar olarak çizer. Denetim şu an **yalnızca bilgi**: Safety Gate'e bağlı değil.
- **Kayıttan oynatma:** 3B ikiz canlı telemetri yerine kayıttan sürülebilir; o kipte yumuşatma kapalıdır (örnek neyse o çizilir). Önizleme veya oynatma açıkken telemetri ikizi sürmez.
- 3B ikiz OpenGL'siz: robot `ui/raster.py` ile numpy'da taranır, gerisi QPainter; yalnızca değişiklikte yeniden çizer.
- Doğru örtüşme için gereken: J3→TCP gerçek mesafesi, ZERO pozunda kolun duruşu, J2/J3 + yönü, gerçek eklem limitleri.

### Gerçek tasarım 3B ikizde (v1.11.0)

- `hmi/robot_hmi/assets/meshes/robot_meshes.npz`: dört parça (`base`, `link1`, `link2`, `link3`), sıfır (dik) duruşta, model çerçevesinde mm; her üçgende malzeme (0 gövde, 1 eklem/yuva, 2 motor) ve `joints` (J2 ekseni noktası, J3 ekseni noktası, J4 korna yüzü). `scene3d.RobotMeshes.poses(q1, q2, q3)` her parçanın dönüşümünü verir.
- Üretmek: `python mechanical/step_to_meshes.py Montaj1.STEP hmi/robot_hmi/assets/meshes/robot_meshes.npz` (build123d + fast-simplification gerekir, yalnız geliştiricide). Tasarım değişince yeniden çalıştır; testler mesh'in kinematikle örtüştüğünü denetler.
- v1.11.1: CAD üçgenlemesi seyreltmeden kullanılır (~22 bin üçgen); her üçgen köşesinde yumuşak normal (`<link>_n`, int8, keskin kenar eşiği 40°). Step motorlar düz kutu, MG996R gövdesi %90 seyreltilir.
- Çizim `ui/raster.py`: 8x8 karolarla örnekleme, z-tamponu, piksel başına gölge (Phong), 2x2 alt örnek. Süre üçgenden çok kapladığı piksele bağlı (geliştirme makinesinde 900x650'de ~170 ms keskin, ~70 ms hareket). Yeşil hedef aynı mesh'le, alfa 60/255.
- Gripper mesh'te yok (MakerWorld modeli paylaşılamaz); `_build_gripper` sade modeli J4 korna yüzüne çizer.

### Katmanlar

```
hmi/robot_hmi/
  config.py       Domain: eklem limitleri, oran, zamanlamalar, veri klasörü
  kinematics.py   FK / analitik IK (3R), zemin kontrolü, şema doğrulamalı config, atomik kayıt
  trajectory.py   Yörünge planlayıcı: MoveL, blendli zincir, eklem uzayı, S-curve profil, XYZ jog hızları
  workspace.py    Erişilebilir çalışma hacmi kesiti, erişim/tekillik denetimi, program kuru planlaması
  protocol.py     ASCII protokol + hata açıklamaları (ileride binary ICD + CRC16)
  safety.py       SafetyValidator (bağlantı, telemetri, kilit, limit, zemin, yol, MoveL, XYZ jog)
  store.py        RobotStateStore (immutable snapshot), RingBuffer, LogBuffer, EventBuffer
  faults.py       Hata kodu kataloğu: kod, Türkçe sebep ve çözüm (alarm bandı, Olaylar, günlük)
  transport.py    ITransport, SerialTransport, MockRobotTransport (fw0.11 ile aynı davranış; gripper=True ile gripper'lı profil)
  controller.py   I/O worker, öncelikli TX kuyruğu, heartbeat, alarm, hız eşitleme, MoveL yükleme
  program.py      Görev şeması (MOVE_J, MOVE_L, WAIT, adım başına blend), ProgramRunner (blendli zincir),
                  EditHistory (geri al/yinele)
  grasp.py        Nesneyi otomatik alma planı (bitirme fikir 3): erişim, tutma noktası, J4, gripper açıklığı, önizleme izleri
  calibration.py  Kalibrasyon matematiği: oran, limit, l3/ofset, Gauss-Newton uyumu (saf numpy)
  report.py       Markdown rapor: durum, model, kalibrasyon, olay geçmişi
  flasher.py      ESP32 firmware yükleme (esptool ayrı süreçte), birleşik imaj ve manifest denetimi
  recorder.py     Asenkron CSV kaydı
  replay.py       Kayıt geri yükleme ve çözümleme (hız, ivme, tork tahmini)
  collision.py    Yasak bölge kutuları, kendi kendine çarpışma, program önizlemesi (kuru koşu)
  backup.py       Ayar yedeği (.zip, SHA256 manifest), doğrulama ve geri yükleme
  roles.py        Operatör / Mühendis rolü, PIN özeti (PBKDF2)
  speedcap.py     Manuel modda uç hızı sınırı (jog oranı, MoveJ tepe hızı, servo °/s)
  updater.py      GitHub yayınlarından sürüm kontrolü, indirme, SHA256 doğrulama, sessiz kurulum
  ui/             main_window, help (F1), firmware_card, pages/ (control, program, monitor, record,
                  events, calibration, settings), widgets, icons, viewer3d
hmi/tests/        pytest: protokol, kuyruk, mock, safety, IK, controller, program, UI (ekransız),
                  firmware simülasyonu, uçtan uca (fwsim.py + test_endtoend.py), kurulum betiği,
                  yörünge/çalışma hacmi (test_workspace.py), kayıt çözümlemesi (test_replay.py),
                  çarpışma ve önizleme (test_collision.py, test_record_ui.py), kalibrasyon, rapor,
                  yardım metni, GitHub Actions betikleri, güncelleyici (test_updater.py),
                  firmware yükleme (test_flasher.py, test_firmware_ui.py)
hmi/installer/    Windows kurulum paketi betiği (RobotHMI.iss, Inno Setup 6)
firmware/test/host/  Firmware masaüstü test düzeneği (sahte Arduino + FastAccelStepper modeli)
```

Testler: `hmi/run_tests.bat` veya `cd hmi && python -m pytest -q tests` (geliştirme bağımlılıkları: `requirements-dev.txt`).

## Sürüm notları

Sürüm numarası tek yerde durur: `hmi/robot_hmi/config.py` içindeki `APP_VERSION`. Kurulum paketi,
exe'nin sürüm bilgisi ve GitHub Actions bu değeri okur (test denetler).

**HMI v1.20.0 / fw0.18 — 23 Aralık 2026**
- Program sayfasında kaldığı yerden devam ve kurtarma adımları.
- İzleme sayfasında I/O kartı: GPIO35/36/39 girişleri ve E-STOP pini canlı (firmware `IO` komutu).

**HMI v1.19.0 — 23 Aralık 2026**
- Operatör / Mühendis rolü: ayar kaydetme, kalibrasyonu ayara yazma, home pozu, firmware, geri yükleme ve seri konsol Mühendis PIN'i ister; Otomatik'e geçince ve 10 dk sonra Operatör'e döner.

**HMI v1.18.0 — 23 Aralık 2026**
- Manuel modda kol ucu en çok 250 mm/s: uzanmış kolda jog, uzun MoveJ ve bilek servoları kendiliğinden yavaşlar; Otomatik'te sınır yok.

**HMI v1.17.0 — 23 Aralık 2026**
- Olaylar'da tür süzgeci, arama, sayaç ve CSV dışa aktarma.
- Ayarlar > Dosyalar: yedekle / geri yükle (.zip, SHA256 doğrulamalı, gizli anahtarsız), ayar bütünlüğü ve değişiklik günlüğü.
- CLEAR FAULT mavi; metin düzeltmeleri; referans alma onayları ve program/Otomatik mod kilitleri.

**HMI v1.16.0 — 23 Aralık 2026**
- Program > Seçili adım: açıları ya da hareket tipini değiştirirken 3B önizlemede hayalet kol ve yol anlık güncellenir; program ve robot Uygula'ya kadar değişmez.

**HMI v1.15.3 — 23 Aralık 2026**
- Simülasyon (MOCK) 6 eksen bilek profiliyle açılır: Kontrol > Jog'da J5 ve J6 satırları, "J5 J6 0°" ve "J5 J6 bırak" görünür ve çalışır.

**HMI v1.15.2 — 23 Aralık 2026**
- Simülasyonda (MOCK) pencereyi saran mor çerçeve kaldırıldı; SİMÜLASYON rozeti duruyor.

**HMI v1.15.0 — 23 Aralık 2026**
- Yeni E-STOP görünümü: sarı-siyah şeritli taban, kırmızı yüz; animasyonsuz, basıldığı anda çalışır.
- 30 hareketli öğe: telemetri nabzı, kayan bildirimler, Olaylar rozeti, ilerleme halkaları (Git, Home, program), kamera geçişi, uç izi, alarm kenarı, boş kayıt sayfasında hareketli kol, açılış ekranı ve diğerleri.

**HMI v1.14.0 — 23 Aralık 2026**
- Üst barda MANUEL / OTOMATİK düğmesi: Otomatik'te jog, elle hareket ve program düzenleme kilitli, yalnız program; Home'a git serbest.
- MOCK'ta SİMÜLASYON rozeti (v1.15.2'ye kadar mor pencere çerçevesi de vardı); gerçek bağlantıda GERÇEK ROBOT rozeti.
- Alarmlar öncelik, neden ve çözümle; Olaylar > Alarm kodları sekmesi.
- Program sayfasında 3B'de bütün noktalar numaralı, MoveJ eğri, MoveL düz; Ayarlar beş kategoride.

**HMI v1.13.0 / fw0.16 — 23 Aralık 2026**
- Bilek modülü v3.1: J5 (eğilme) ve J6 (dönme) firmware'de (`esp32dev-6eksen` profili), Kontrol sayfasında ve 3B ikizde. Kinematik 6 eksen; dik duruş artık tekil değil.
- Ayar dosyası `design_rev` 3: `l3` = J3 → J4 servo üstü (251.1). Eski elle girilmiş l3 değeri 82.4 mm kısaltılarak çevrilir.

**HMI v1.12.0 — 22 Aralık 2026**
- Daha canlı arayüz: eklem çubukları akarak gider, butonlarda basma dalgası, gripper açıklık halkası, firmware yüklemede akan ilerleme çubuğu, onay kutuları yerine kayan anahtarlar.
- Yeni bağımlılıklar: superqt, PySide6-Fluent-Widgets (GPLv3). `run_hmi.bat` ile açanlarda kendiliğinden kurulur.

**HMI v1.11.6 / fw0.13 — 17 Aralık 2026**
- Servo pinleri değişti: J4 bilek **GPIO23**, gripper **GPIO32** (kartta GPIO16/22 yok). Bilek ve gripper profilini yeniden yükleyin; kablolar da yeni pinlere.
- Joystick kaldırıldı (profilleri de); homing `JOG` ile.

**HMI v1.11.5 — 17 Aralık 2026**
- 3B ikiz ekran kartıyla (OpenGL) çizilir: döndürme, yakınlaştırma ve kol hareketi akıcı (eski yol 6–11 fps). GL yoksa yazılımsal yol; `ROBOT_HMI_3D=software` ile zorlanır.
- Pencere düğmeleri sağ üstte, E-STOP'un sağında (küçült, büyüt, kapat).
- Kontrol: Hazırlık rehberi sağ sütunda Gripper'ın altında; J4 satırı ve Gripper kartı her zaman görünür, kullanılamazken pasif.

**HMI v1.11.4 — 17 Aralık 2026**
- Güncelleme kontrolü artık GitHub API'ye gitmiyor: `latest.json` doğrudan indirme adresinden (`releases/download/dev/latest.json`, kararlıda `releases/latest/download/`) okunur. Anahtarsız API saatte 60 istekle sınırlı ve aynı internet çıkışını paylaşan herkesle ortak; dolunca "HTTP Error 403: rate limit exceeded" görünüyordu. API yalnızca erişim anahtarı girilmişse (özel depo) ya da doğrudan adres okunamazsa kullanılır.
- Sınır yine dolarsa kırmızı uyarı yok: durum satırında "ertelendi", otomatik kontrol sınırın bitiş saatine (`X-RateLimit-Reset`) kadar bekler; elle kontrol her zaman dener.

**HMI v1.11.3 — 17 Aralık 2026**
- Yeni arayüz tasarımı: macOS tarzı çerçevesiz pencere (yuvarlak kapat/küçült/büyüt), tek yazı tipi, tek vurgu rengi, yumuşak cam kartlar, ince gölge, kısa geçiş animasyonları (jog ve E-STOP gecikmesiz).
- Kontrol sağ paneli (Sürücü, Jog J1–J4, Gripper) 1366x768'den 1920x1080 %150'ye kadar kaydırmasız sığar; Hedefe git 3B görünümün altında. Ayarlar dışında hiçbir sayfa ekrandan taşmaz.
- Dolu mavi alanlar şeffaf vurguya döndü; okunaklı WCAG AA metin; kaydırıcıdaki mavi çerçeve hatası giderildi.
- CI "Ekran görüntüleri" işi dört ekran ayarında önce/sonra görüntüsü ve taşma raporu üretir.

**HMI v1.11.2 — 17 Aralık 2026**
- Kurulum, açık uygulamayı kendisi kapatır. Windows'un Restart Manager'ı tek dosya exe'yi kapatamıyordu: "uygulamalar kapatılamadı" uyarısı, sonra "kod 5" (erişim reddedildi). Artık önce uygulamanın kapanması beklenir, sonra kapat isteği gönderilir, olmazsa sorularak zorla kapatılır. Uygulama içinden güncellemede kurulum bitince uygulama yeniden açılır (`/RELAUNCH=1`).
- Kurulum eski sürümleri ve gereksiz dosyaları siler: `%APPDATA%\RobotHMI\updates` içindeki indirilmiş eski paketler, Indirilenler'deki `RobotHMI-Setup-*.exe`, `RobotHMI.exe`, `RobotHMI (n).exe`, kurulum klasöründeki `*.old`/`*.part`/`robothmi_update.cmd`, `%TEMP%` içinde eski sürümlerin bıraktığı açılmış kopyalar (`_MEI*`, yalnızca içinde `robot_hmi\assets` olanlar ve kullanımda olmayanlar). **Ayarlar, kalibrasyon, programlar ve kayıtlar silinmez.**
- Kurulum elle açılmışken uygulama kapanışta ikinci bir kurulum başlatmaz (`SetupMutex`).
- Firmware yüklenirken Güncelle düğmesi kurulumu başlatmaz (kurulum gerekirse uygulamayı zorla kapatır; yarıda kalan yükleme ESP32'yi boş bırakırdı).
- İndirilmiş güncellemeler uygulama kapatılmadan önce silinir: eski sürümler kapanırken indirdikleri (belki daha eski) paketi başlatıp sürümü geri düşürmesin. Ayrıntı: `docs/regression/2026-12-17-kurulum-uygulamayi-kapat-regression-analysis.md`.
- CI'da yeni "Kurulum denemesi (Windows)" işi: gerçek paketi kurar, temizliği ve uygulama açıkken güncellemeyi dener.

**HMI v1.11.1 — 17 Aralık 2026**
- 3B ikizde parçalar düz ve pürüzsüz görünür: üçgen izi ve kenar çizgileri yok (yeni numpy tarayıcı, yumuşak normaller, kenar yumuşatma).
- Yeşil hedef önizlemesi de gerçek tasarımın parçalarıyla, yarı saydam çizilir.

**HMI v1.11.0 — 17 Aralık 2026**
- 3B ikiz Berke'nin gerçek tasarımıyla çizilir (`Montaj1.STEP`'ten dört parça mesh'i, J1–J3 ile döner; gripper sade).
- Boylar `Montaj1.STEP`'ten: `h1` 162.8, `l2` 248.2, `lateral` 40.9 mm (`l3` 333.5 aynı).
- Eski sürümün kaydettiği ayarda kalan eski varsayılan boylar (ör. `l3` 190) tasarım değerine çevrilir; ön kol artık kısa görünmez.

**HMI v1.10.2 — 17 Aralık 2026**
- Güncelleme kontrolü artık yanlışlıkla "Sürüm güncel" demiyor. Sebep: `latest.json` indirilemeyince sürüm `dev` etiketinden okunuyordu; etikette sayı olmadığı için 0.0.0 sayılıp yeni sürüm hiç görülmüyordu. Şimdi sürüm Setup dosyasının adından (ya da yayın notundan) okunur, `latest.json` bir kez daha denenir, sürüm hiç okunamazsa hata gösterilir.
- GitHub bağlantısında Windows sertifika deposuna `certifi` kökleri eklendi: latest.json indirmesinin Windows'ta düşmesinin en olası sebebi depoda eksik kök sertifika.
- "Sürüm güncel" mesajı yayındaki en yeni sürümü de yazar.
- Not: v1.10.1 ve öncesi kurulu PC bu düzeltmeyi almak için **bir kez elle** güncellenmeli.

**HMI v1.10.1 — 17 Aralık 2026**
- Kontrol: J4, Jog kartında J1–J3 gibi bir satır (basılı tut ve adım); ayrı J4 kartı ve kaydırıcılar kaldırıldı.
- Gripper kartı: Aç · Tut · Kapat · Bırak tek sırada, aynı boyda.

**HMI v1.10.0 / fw0.12 — 16 Aralık 2026**
- J4 bilek servosu (MG996R, GPIO16, ±90°): Kontrol ve Ayarlar'da J4 kartı, `J4`/`J4OFF`/`J4CAL`/`JOG 4`, telemetride J4.
- 3B görünümde J4 yuvası ve sade gripper; uç boyu `l3` = 333.5 mm.
- Program'a J4 adımı (dosya şeması v4).
- Firmware yükleme: "Bilek ve gripper" profili.
- 51 yeni test (toplam 563).

**HMI v1.9.0 — 13 Aralık 2026**
- Ekranda ve güncelleme karşılaştırmasında tam derleme sürümü (`1.9.0.N`); "hep 1.8 görünüyor" hatası giderildi.
- Özel depo için erişim anahtarı; indirilen güncelleme kapanışta kendiliğinden kurulur; Güncelle düğmesi tek tık.
- Karttaki firmware eskiyse uyarı ve yükleme önerisi (motorlar kapalıyken, onayla).
- 35 yeni test (toplam 440, fw0.8 düzeltmesiyle birlikte).

**HMI v1.8.0 — 12 Aralık 2026**
- Arayüz tasarım sistemi elden geçirildi: token tabanlı tema (`theme.py`), WCAG AA kontrast, odak
  halkaları, tutarlı bileşenler (`Card`, `FieldRow`, `Toolbar` vb.), renk körü uyumlu grafik serisi.
- Fusion paleti koyuya çekildi; `QTextBrowser` ve tema dışı bileşenler artık okunur.
- Yedi sayfanın tamamı gözden geçirildi: program sayfasında boş durum ve iki satır çalıştırma kartı,
  izleme/kayıtta çizgi deseni, olaylarda alarm rozeti, kalibrasyon/ayarlarda onay diyalogları.
- Üst bar dar pencerede marka bloğunu gizleyerek E-STOP taşmasını önler.
- 42 yeni tasarım testi (toplam 393).

**HMI v1.7.0 — 12 Aralık 2026**
- Bütün açık dallar tek dalda birleştirildi (yörünge/kinematik, güvenlik, kayıt-analiz, kalibrasyon,
  firmware düzeltmeleri, arayüzden firmware yükleme); 353 test geçiyor.
- **Otomatik güncelleme:** uygulama GitHub yayınlarını kontrol eder, paketi indirir, SHA256 doğrular
  ve onayla sessizce kurup kendini yeniden başlatır.
- Arayüz yedi sayfa oldu (Kayıt ve Kalibrasyon birlikte): `Ctrl+1..7`, Kalibrasyon `Ctrl+6`.

**HMI v1.5.0 — 12 Aralık 2026**
- Kalibrasyon sayfası: redüktör oranı, eklem limitleri, `l3` / yanal ofset, çok noktalı uyum.
- Uygulama içi yardım (F1) ve Olaylar sayfasından Markdown rapor.
- GitHub Actions: her itmede testler ve firmware derlemesi; etiketle Windows paketi.
- 211 test (önceki sürümde 156).

**HMI v1.4.0 — 12 Aralık 2026** (ayrı dal, PR #4)
- Güvenlik ve hata yönetimi: sürücü hatası izleme, güç kesintisi sonrası kurtarma, hata kodu kataloğu.

**HMI v1.3.0 — 12 Aralık 2026**
- Windows kurulum paketi (Inno Setup), program editöründe geri al/yinele, uçtan uca firmware testleri.

**HMI v1.2.1 — 12 Aralık 2026**
- Beş sayfalı arayüz, kalıcı home pozu, program kaydet/oynat, MoveL ve XYZ jog, zemin koruması.

**Firmware fw0.11 — 13 Aralık 2026**
- Gripper altyapısı: `esp32dev-gripper` profili (servo, GPIO22), `GRIP`/`GRIPOFF`/`GRIPCAL`, telemetride gripper alanları. Varsayılan profil eskisi gibi.

**Firmware fw0.10 — 13 Aralık 2026**
- Yeni **Akım test yazılımı** profili (`esp32dev-akim-test`): boşta kalan J1'in sürücüsü 2 s sonra bırakılır (cızırtı ve ısınma); hareketten önce yeniden açılır. Varsayılan profil eskisi gibi. J2/J3 için `PDN` → GND önerisi.

**Firmware fw0.6 — 12 Aralık 2026**
- Fiziksel E-STOP (`esp32dev-estop` profili), yörünge yürütme (fw0.5), `ZERO j1 j2 j3` (fw0.4).

### Otomatik derleme (GitHub Actions)

| Betik | Ne zaman | Ne yapar |
|---|---|---|
| `.github/workflows/test.yml` | her itme, her pull request | Linux ve Windows'ta 447 testi koşar; dört firmware profilini derler |
| `.github/workflows/release.yml` | **main'e her itme**, `v*` etiketi, elle çalıştırma | Önce ESP32 `.bin` imajlarını derler ve `assets/firmware` içine gömer, sonra testler + `RobotHMI.exe` + kurulum paketi + `latest.json`. main'de `dev` ön-sürümünü tazeler (geliştirme kanalı), etiketle kararlı yayın açar |
| `.github/workflows/firmware.yml` | firmware değişince, `v*` etiketi, elle | Beş profili derler, birleşik `.bin` + `manifest.json` üretir |

Yeni sürüm yayınlama: `APP_VERSION`'ı artır, bu bölüme notu ekle, `git tag v1.9.0 && git push --tags`.

**İlk yayın 12 Aralık 2026'da main'de çalıştı ve doğrulandı:** `dev` ön-sürümü `RobotHMI.exe`,
`RobotHMI-Setup-1.7.0.exe` (66.9 MB) ve `latest.json` ile oluştu; manifestteki sürüm `1.7.0.1`
(yüklü 1.7.0'dan yeni sayılır) ve indirilen paketin SHA256'sı manifestle birebir aynı çıktı.
Kurulumun kendisi yalnızca Windows'ta denenebilir.

## Açık konular

1. **Eksen sayısı:** 3 NEMA17 + J4/J5/J6 MG996R + gripper (bilek modülü v3.1, 22 Aralık): 6 eksen.
2. **Omuz torku:** J2 payı sınırda (yukarıdaki tahmin varsayımlara bağlı). Gerçek link kütleleri ve yük gerekli.
3. **Link boyları:** `Montaj1.STEP`'ten 162.8 / 248.2 mm, J3→TCP 333.5 mm, yanal 40.9 mm (gerçek kolda doğrulanmalı). Yanal ofset (kol dikken ucun taban ekseninden yana kaçıklığı) ölçülmeli. Ölçüm aracı hazır: Kalibrasyon sayfası 4. ve 5. adım.
4. **HMI ve donanım uyumsuzluğu:** HMI spesifikasyonu limit switch bitmask, donanım E-Stop ve 6 motorlu yapı varsayıyor. Mevcut donanımda limit switch/enkoder yok, prototip 1'de 3 step motor var. Protokol bu donanıma göre uyarlandı (ASCII, 3 eksen); binary ICD sonraki faz.
5. **Kütle verisi:** SolidWorks kütlesi güvenilmez (dolu parçalar, gerçek olmayan çark/motor). Tasarım bitince gerçek dolgu ve motor kütleleriyle yeniden alınmalı.
6. **Donanım E-Stop:** varsayılan profilde kapalı; acil durdurma şu an USB + yazılıma bağlı. Buton bağlanınca `esp32dev-estop` profili yüklenir. İlk testte 24 V hattını kesen fiziksel anahtar kullanılmalı.
7. **Home ve sıfır:** Açılar hep dik duruşa (0°) göredir; home ayrı bir pozdur ve `robot_config.json` içinde `home` olarak saklanır. Böylece home değişince limitler, zemin koruması ve kayıtlı programlar bozulmaz. Enkoder olmadığı için cihaz açılışta kolun dik olduğunu sanar; ekrandaki poz gerçek kolla uyuşmuyorsa "Burayı home yap" yanlış referans verir.
8. **Bilek servolarının yönü ve sıfırı:** J4/J5/J6'nın pozitif yönü modelde sağ el kuralıyla varsayıldı; gerçek servoda 0° (1500 µs) ve yön, kornanın dişe oturuşuna göre kalibrasyonla teyit edilmeli. Bilek mesh'i ile kinematik arasında montaj kaynaklı ~0.7° eğiklik var (3B'de en çok ~2 mm).

## Eski plan (geçersiz)

4x MG996R + 3x MG90S ile tam servo tahrik.

## Lisans

Henüz belirlenmedi.

---

## HMI spesifikasyonu (kullanıcı tanımı)

Aşağıdaki bölüm HMI için bağlayıcı mimari ve güvenlik spesifikasyonudur. **Prototip 1 sapmaları:** haberleşme şimdilik satır tabanlı ASCII (binary ICD sonraki faz), limit switch/enkoder/hardware E-Stop bitleri yok, eksen sayısı 3, gripper yok. Güvenlik kuralları (E-Stop, Heartbeat, Dead-Man, Safety Gate, Latched Alarm) aynen geçerli.

Bu bölüm, Windows tabanlı Robot Kol Kontrol Arayüzü (HMI) projesinin mimari kurallarını, haberleşme standartlarını, güvenlik zorunluluklarını ve aşamalı iş planını tanımlar. Tüm kod geliştirme, refactoring ve test süreçlerinde bu belgedeki prensiplere kesin olarak uyulmalıdır.

---

### 1. Proje Özeti ve Amaç

Bu proje, çok eksenli bir robot kolu Windows üzerinden güvenli şekilde kontrol etmek, gerçek zamanlı telemetri verilerini izlemek, kinematik hesaplamalarla Kartezyen hareket sağlamak, görev (Teach & Playback) yürütmek ve 3D dijital ikiz ile simülasyon yapmak için geliştirilen masaüstü uygulamasıdır.

**Temel Tasarım Felsefesi:**
* **Güvenlik Öncelikli (Safety-First):** E-Stop, Heartbeat, Soft Limits ve Dead-Man Switch mekanizmaları opsiyonel değil, çekirdek gereksinimdir.
* **Deterministik ve Donmayan Arayüz:** I/O, kinematik ve disk işlemleri UI thread'inden tamamen izoledir.
* **Donanım Bağımsızlık:** Tüm haberleşme `ITransport` soyutlaması üzerinden yürür; gerçek donanım olmadan `MockRobotTransport` ile tam simülasyon (Dry-Run) yapılabilir.

---

### 2. Mimari ve Thread Topolojisi (KATI KURALLAR)

Uygulama **Katmanlı Mimari (Layered Architecture)** ve **Strict Thread Isolation** prensibiyle yapılandırılır:

1. **Presentation Layer (UI Thread):**
   * Yalnızca `RobotStateStore` üzerindeki immutable snapshot'ları render eder ve kullanıcı aksiyonlarını komut olarak iletir.
   * **YASAK:** Seri port okuma/yazma, IK iterasyonları, dosya I/O veya `sleep()` çağrıları UI thread'inde kesinlikle yapılmaz.
   * **Görsel Kural:** Nötr koyu gri/antrasit endüstriyel tema kullanılır. Parlak kırmızı, sarı ve yeşil yalnızca alarmlar, acil durumlar ve aktif donanım uyarıları için ayrılır.
2. **Application Layer (Orchestration & Task Engine):**
   * Görev yürütücü (`TaskExecutionEngine`), durum makinesi (FSM), komut doğrulama (`SafetyValidator`) ve global E-Stop kesme hattını yönetir.
3. **Domain Layer (Pure Math & Models):**
   * İleri/Ters Kinematik (FK/IK), yörünge planlayıcı (`MoveJ`, `MoveL`), DH parametreleri ve veri modelleri.
   * Saf (pure) fonksiyonlardan oluşur; UI veya donanım kütüphanelerine bağımlılığı yoktur.
4. **Infrastructure Layer (Worker Threads):**
   * `ITransport` implementasyonları (`SerialTransport`, `UdpTransport`, `MockRobotTransport`), sabit bellekli `RingBuffer`, konfigürasyon/proje persistence ve asenkron loglayıcı.

---

### 3. Zorunlu Güvenlik ve HMI Kuralları

Kod üretirken aşağıdaki mekanizmalar **asla** bypass edilmemelidir:

* **Global E-Stop:** Her ekranda sabit, `Space`/`ESC` global event filter'ına bağlıdır. Tetiklendiğinde: (1) Task Runner durdurulur, (2) TX kuyruğu temizlenir (flush), (3) `P0` öncelikli `CMD_ESTOP` art arda gönderilir.
* **Heartbeat / Watchdog:** PC her `200 ms`'de bir `CMD_HEARTBEAT` gönderir. MCU `1500 ms` sinyal almazsa `FAULT_COMM_TIMEOUT` durumuna geçip kontrollü duruş/fren uygular. HMI ilk HB'yi bağlantıdan 1.5 sn sonra gönderir.
* **Dead-Man Switch (Hold-to-Jog):** Manuel sürüşte "sonsuza kadar dön" komutu gönderilmez. Buton basılı kaldıkça her `50–100 ms`'de `CMD_JOG_TICK(axis, vel, ttl_ms=150)` gönderilir. `MouseRelease`, `KeyRelease` veya `WindowFocusOut` anında `CMD_STOP` basılır.
* **Speed Override (%10–%100):** Tüm hareket komutlarının hız ve ivme parametreleri global hız çarpanıyla ölçeklenir.
* **Safety Gate:** `ITransport`'a inen her hareket komutu önce `SafetyValidator` filtresinden (Soft Limits, Reachability, Singularity) geçer.
* **Latched Alarms:** `CRITICAL` alarmlar sebep ortadan kalksa bile kilitli kalır; kullanıcı `CMD_CLEAR_FAULT` tetiklemeden yeni hareket komutları bloke edilir.

---

### 4. Haberleşme Protokolü (ICD) Özeti

Yüksek hızlı (50–100 Hz) telemetri ve deterministik komut akışı için binary çerçeveleme kullanılır:

```text
[SOF: 2B (0xAA 0x55)] [VER: 1B] [TYPE: 1B] [SEQ: 2B] [LEN: 1B] [PAYLOAD: 0..N B] [CRC16-CCITT: 2B]
```

* **Öncelikli TX Kuyruğu:** `P0: ESTOP/STOP` > `P1: HEARTBEAT/ACK` > `P2: JOG/OVERRIDE` > `P3: MOVE/CONFIG`. Kuyruk dolarsa yalnızca eski `JOG` paketleri düşürülür (drop-oldest).
* **Komut Tipleri:** `CMD_ESTOP (0x01)`, `CMD_STOP (0x02)`, `CMD_ENABLE (0x03)`, `CMD_HOME (0x04)`, `CMD_JOG (0x10)`, `CMD_MOVE_J (0x11)`, `CMD_MOVE_L (0x12)`, `CMD_GRIPPER (0x20)`, `CMD_HEARTBEAT (0x30)`, `TLM_STATE (0x80)`, `ACK_NACK (0x90)`.
* **MCU FSM:** `BOOT -> IDLE -> HOMING -> READY -> MOVING -> PAUSED -> SLEEP -> FAULT / ESTOP`.
* **I/O Bitmask (`uint16_t`):** `Bit 0..5`: Limit Switchler, `Bit 6`: Motor Enable, `Bit 7`: Hardware E-Stop, `Bit 8..9`: End-Effector, `Bit 10..15`: Driver Fault/Overtemp.
* **MCU Kuralı:** RX alımı ISR/DMA + ring buffer + non-blocking state-machine parser ile yapılır (`delay()` ve bloklayıcı seri okuma yasaktır).

---

### 5. Veri, Kinematik ve Dosya Standartları

* **Telemetri & Grafik:** Veri alımı 50–100 Hz'de sabit boyutlu `RingBuffer`'a yazılır; UI grafikleri ayrı timer ile sabit `20–30 FPS`'de snapshot okuyarak çizilir.
* **Kinematik:**
  * Parametrik DH modeli (`robot_config.json`, şema doğrulamalı).
  * Dahili oryantasyon temsili **Quaternion** (Gimbal Lock önleme); UI'da Euler RPY gösterimi.
  * IK çözücü: Analitik (mümkünse) veya **Damped Least Squares (DLS)**; `q_init` her zaman mevcut eklem açılarıdır.
  * `MoveL` için LERP + SLERP örneklemesi, her ara noktada IK residual (< 0.5 mm) ve Jacobian tekillik/hız sıçraması kontrolü.
* **Görev Dosyaları & Persistence:**
  * Versiyonlu JSON şeması (`schema_version`, `steps`: `MOVE_J`, `MOVE_L`, `GRIPPER`, `WAIT`). Prototip 1: `schema_version` 2, adımlarda isteğe bağlı `blend`; sürüm 1 dosyaları da açılır (blend = 0).
  * Dosya kayıtları **Atomic File Save** (`.tmp` -> `fsync` -> `replace`) ile yapılır.
  * Telemetri `.csv`/`.jsonl` kayıtları ayrı bounded queue üzerinden asenkron diske yazılır.

---

### 6. Geliştirme Yol Haritası (WBS)

Geliştirme 6 bağımsız fazda ilerler. Bir fazın **Tamamlanma Kriteri (DoD)** sağlanmadan sonraki faza geçilmez.

#### Faz 1: Sistem Mimarisi, ICD ve Haberleşme Katmanı
* **WP 1.1:** Binary/JSON ICD tanımı, CRC16 doğrulama, `SEQ`/`ACK`/`NACK` ve Heartbeat protokolü.
* **WP 1.2:** MCU tarafı non-blocking parser, deterministik step/PWM döngüsü ve periyodik telemetri yayını.
* **WP 1.3:** `ITransport` arayüzü ve fault-injection destekli `MockRobotTransport` simülatörü.
* **DoD:** PC ile MCU (veya Mock) arasında kayıpsız çift yönlü komut/telemetri akışı ve CRC/timeout testlerinin geçmesi.

#### Faz 2: Çekirdek Masaüstü Uygulaması (MVP) ve Manuel Kontrol
* **WP 2.1:** MVVM/Store yapısı, koyu endüstriyel tema, sabit üst bar (Port, FSM Durumu, Speed Override, Global E-Stop).
* **WP 2.2:** Asenkron I/O worker, öncelikli TX kuyruğu, otomatik COM tarama ve kablo kopma (hot-plug) yönetimi.
* **WP 2.3:** Dead-Man Switch tabanlı Joint Jog paneli, sıralı Homing sekansı, Motor Enable/Sleep ve Gripper kontrolü.
* **DoD:** Tüm eksenlerin arayüzden güvenle sürülmesi, focus kaybında jog'un durması ve <50 ms E-Stop tepkisi.

#### Faz 3: Telemetri Pipeline, Tanılama ve Koruma Katmanı
* **WP 3.1:** Sabit bellekli `RingBuffer` ve 20–30 FPS canlı grafikler (açı, hız, hata, akım/sıcaklık).
* **WP 3.2:** I/O bitmask LED göstergeleri, latched alarm merkezi, alarm katalogu ve seri konsol.
* **WP 3.3:** Şema doğrulamalı `robot_config.json`, `SafetyValidator` (Soft Limits) ve asenkron CSV oturum kaydı.
* **DoD:** 50 Hz telemetri altında sıfır UI donması, soft-limit engellemesi ve temiz CSV dışa aktarımı.

#### Faz 4: Kinematik Motor ve Yörünge Planlayıcı
* **WP 4.1:** Parametrik DH matrisi ve `JointMapper` (step <-> radyan dönüşümü).
* **WP 4.2:** FK, DLS tabanlı IK çözücü, zaman senkronlu `MoveJ` ve LERP/SLERP tabanlı `MoveL`.
* **WP 4.3:** Reachability (IK residual), Jacobian tekillik ve eklem hız sıçraması kontrolleri.
* **DoD:** 1000 rastgele konfigürasyonda FK/IK round-trip testlerinin geçmesi ve Kartezyen hedeflere güvenli hareket.

#### Faz 5: Öğretme (Teach & Playback) ve Görev Yürütme Motoru
* **WP 5.1:** Tiplenmiş görev şeması (AST) ve Waypoint/Program editörü.
* **WP 5.2:** `TaskExecutionEngine` (`STEP`, `SINGLE`, `LOOP`, `PAUSE`, `RESUME`) ve adım bazlı execution timeout.
* **WP 5.3:** Atomic Save/Load proje yönetimi ve Command Pattern tabanlı Undo/Redo yığını.
* **DoD:** Çok adımlı bir senaryonun kaydedilip, yüklenip Step ve Auto modlarda sorunsuz yürütülmesi.

#### Faz 6: 3D Dijital İkiz, Dry-Run Simülasyonu ve Dağıtım
* **WP 6.1:** Optimize edilmiş STL parçalarıyla hiyerarşik Scene Graph (`Base -> J1..J6 -> TCP`), TCP Triad, Ghost Preview ve Trajectory Ribbon.
* **WP 6.2:** `MockRobotTransport` üzerinden 1x–5x hızında Dry-Run önizleme modu.
* **WP 6.3:** Soak test (8–12 saat bellek sızıntısı testi), rolling crash logs (`%APPDATA%\RobotHMI\logs\`) ve Windows installer (`.exe` / `.msi`).
* **DoD:** Canlı 3D takip, uzun süreli kararlılık testlerinin geçmesi ve bağımsız Windows kurulum paketinin üretilmesi.

---

### 7. Test ve Kod Kalitesi Beklentileri

* **Unit Testler:** FK/IK doğruluğu, CRC16, paket bölünme/birleştirme (fragmentation/reassembly), `SafetyValidator` sınır durumları ve görev şeması serileştirme.
* **Entegrasyon & Stres Testleri:** 100 Hz Mock telemetri altında RAM/handle kararlılığı, hareket ortasında bağlantı koparma ve E-Stop gecikme ölçümü.
* **Hata Yönetimi:** Yakalanmayan tüm exception'lar global hook ile loglanmalı ve mümkünse donanıma acil duruş komutu denenmelidir.
