with open("C:/Users/rsddi/AppData/Local/Programs/Python/Python311/Lib/site-packages/streamlit/static/static/js/index.k-9rUdPI.js", "r", encoding="utf-8", errors="ignore") as f:
    c = f.read()

import re
matches = re.findall(r'(\btheme\b[^;{}]{0,100})', c)
print(f"Total matches in index.js: {len(matches)}")
for m in matches[:10]:
    print("Match:", m)

