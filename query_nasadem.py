import planetary_computer as pc, pystac_client
cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1",
                                modifier=pc.sign_inplace)
bbox=[-75.2,42.3,-71.8,45.4]
s=cat.search(collections=["nasadem"], bbox=bbox)
items=list(s.items())
print("NASADEM items covering bbox:",len(items))
for it in items[:20]:
    print(" ",it.id, "assets:", list(it.assets.keys()))
