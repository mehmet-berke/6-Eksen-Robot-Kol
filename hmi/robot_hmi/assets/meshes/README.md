# Gerçek tasarımı 3B ikize aktarmak (STL)

Şu an 3B ikiz, `robot_config.json`'daki link ölçüleriyle **parametrik** çizilir ve
motorlarla 1:1 hareket eder. Kendi SolidWorks parçalarını giydirmek için:

1. Tasarımı **ZERO (home) pozunda** sabitle (uygulamada ZERO verdiğin duruş).
2. Her hareketli segmenti ayrı STL olarak dışa aktar, **mm** biriminde, robot taban
   ekseni orijinde olacak şekilde:
   - `base.stl`  — taban (sabit, J1 ile dönmeyen kısım)
   - `link1.stl` — J1 ile dönen gövde
   - `link2.stl` — üst kol (J2 ile dönen), J2 ekseni etrafında
   - `link3.stl` — ön kol (J3 ile dönen), J3 ekseni etrafında
3. Dosyaları bu klasöre koy.
4. Ayrıca her linkin hangi eklem çerçevesine bağlı olduğunu `robot_config.json`'daki
   `h1, a1, l2, l3` ve ZERO ofsetleri belirler; tasarım kesinleşince bu değerleri
   birlikte güncelleriz.

Not: STL giydirme, tasarım ve ZERO duruşu kesinleştikten sonra devreye alınacak.
Parça sayısı çoksa STL'leri ~%20'ye indirgemek (decimate) akıcılığı korur.
