import os

YASAKLI_KLASORLER = ['venv', '__pycache__', '.git', 'logs', 'instance']

GECERLI_UZANTILAR = ['.py', '.html', '.css', '.js', '.bat', '.env.example']

with open("torunnet_tum_kodlar.txt", "w", encoding="utf-8") as cikti:
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in YASAKLI_KLASORLER]
        
        for file in files:
            if any(file.endswith(ext) for ext in GECERLI_UZANTILAR):
                dosya_yolu = os.path.join(root, file)
                
                if file in ["torunnet_tum_kodlar.txt", "birlestir.py", "sistem_hatasi.log"]:
                    continue
                    
                cikti.write(f"\n\n{'='*60}\n")
                cikti.write(f"DOSYA YOLU: {dosya_yolu}\n")
                cikti.write(f"{'='*60}\n\n")
                
                try:
                    with open(dosya_yolu, "r", encoding="utf-8") as f:
                        cikti.write(f.read())
                except Exception as e:
                    cikti.write(f"# Okuma hatasi: {e}\n")

print("İşlem tamam aga! 'torunnet_tum_kodlar.txt' dosyası hazır.")