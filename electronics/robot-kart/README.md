# Robot Kart

ESP32 tabanlı robot kontrol kartı. 100 × 100 mm, 2 katman, elle lehimlemeye uygun (0805, SMB, THT). KiCad 10 projesi.

![Üst görünüm](robot-kart-ust.png)

## Durum

**v0.4 – henüz üretilmedi ve denenmedi.** KiCad 10.0.4'te ERC ve DRC 0 hata, 0 uyarı.

v0.3'ten farkı: E-STOP GPIO34'e, Limit 1 GPIO36'ya taşındı, J6 ekseni için dördüncü servo çıkışı (GPIO4) eklendi. Pinler firmware fw0.17 ile aynı. Ayrıntı: [V0.4.md](V0.4.md).

Üretime göndermeden önce doğrulanacaklar:

- [ ] TMC2209 modüllerinin modeli ve pin sırası
- [ ] Alınacak 38 pinli ESP32 kartının pin sırası

## Özellikler

- 38 pinli ESP32 DevKit (WROOM-32), dişi header üzerinde (sıra aralığı 22,86 veya 25,4 mm)
- 3 × TMC2209 StepStick, tek UART hattında (adres 0, 1, 2)
- 4 × servo çıkışı: 3,3 V sinyal, 330 Ω seri direnç, açılışta 10k pull-down
- 3 × limit switch ve E-STOP algılama: 4k7 pull-up, 1k + 100 nF filtre
- 24 V giriş: sigorta, ters bağlantı ve ani gerilim koruması
- E-STOP, motorların ve servoların 24 V'unu keser; ESP32 açık kalır
- Buck modülleri kart dışında, klemensle: XL4016 (servo), LM2596 (ESP32)
- Montaj delikleri: 4 × M3, merkezler arası 92 × 92 mm

## Klemensler

| Klemens | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- |
| J1 | 24 V + | GND | E-STOP 1. NC kontak | E-STOP 1. NC kontak |
| J2 LM2596 | IN+ | IN- | OUT- | OUT+ |
| J3 XL4016 | IN+ | IN- | OUT- | OUT+ |

E-STOP'un 2. NC kontağı J13'e bağlanır. 1. kontak motor ve servo akımının tamamını taşır: en az 24 V DC 5 A (DC-13) ya da araya röle.

## ESP32 pinleri

| İşlev | GPIO |
| --- | --- |
| STEP 1 / 2 / 3 | 25 / 14 / 18 |
| DIR 1 / 2 / 3 | 26 / 13 / 19 |
| EN 1 / 2 / 3 | 27 / 33 / 21 |
| SERVO1 / 2 / 3 / 4 | 23 / 32 / 17 / 4 |
| TMC UART TX / RX | 16 / 22 |
| Limit 1 / 2 / 3 | 36 / 35 / 39 |
| E-STOP | 34 |

UART adresleri MS1/MS2 ile seçildiği için mikroadım firmware'den UART ile ayarlanmalı.

## Servo başlıkları

Başlık adları eksen adlarıyla aynı değildir, karttaki SERVO yazısına bak. Pin sırası hepsinde S / + / -.

| Kart yazısı | Başlık | Eksen | GPIO |
| --- | --- | --- | --- |
| SERVO1 | J4 | J4 bilek (MG996R) | 23 |
| SERVO2 | J5 | Gripper (MG90S) | 32 |
| SERVO3 | J6 | J5 bilek (MG996R) | 17 |
| SERVO4 | J14 | J6 bilek (MG996R) | 4 |

Üç MG996R birden kalkarsa yaklaşık 7 A çekebilir: XL4016 soğutuculu olsun. F3 (T6.3A) sık atarsa T8A kullan.

## İlk çalıştırma

1. ESP32, sürücüler ve servolar takılı olmasın; JP1 ve F3 çıkık olsun.
2. LM2596'yı 5,0 V'a, XL4016'yı 5,0-5,5 V'a ayarla.
3. F3 ve JP1'i tak, gerilimleri ölç, sonra modülleri tak.
4. USB takılıyken JP1 çıkık olmalı; yalnız ESP32'nin 5 V'unu keser.

## Dosyalar

- `robot-kart.kicad_pro`: KiCad 10 ile açılacak proje
- `robot-kart-sema.pdf`: şema
- `robot-kart-gerber-v0.4.zip`: PCB üreticisine yüklenecek Gerber dosyası
- [MALZEME.md](MALZEME.md): alınacak parçalar, mağaza linkleri ve fiyatlar
- [LEHIMLEME.md](LEHIMLEME.md): elle lehimleme sırası ve ilk enerji
- `robot.kicad_sym`, `robot.pretty`: projeye özel sembol ve footprint'ler
- `tools/`: şemayı ve kartı üreten betikler. Yeniden çalıştırılırsa KiCad'de elle yapılan değişikliklerin üzerine yazar.
