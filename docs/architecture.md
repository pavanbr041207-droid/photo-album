# Architecture

```
photos --> images.prepare ---> working copy (1200 px "proxy"), metadata
                |
                +--> rating / faces / junk / duplicates  (all read the proxy)
                |
        project.apply_filters  --> which photos are in the album, with reasons
                |
        theme_picker / themes  --> theme + user style
                |
        fillplan | layouts     --> pages of frames (mm): box, inner, crop centre, zoom, rotation
                |
          album.json  <---------- the editable project (linked to the original photos)
           |        |
     editor (web)   render_project --> compress.derive_all --> WeasyPrint --> PDF (with album.json embedded)
```

- `images.py` finds photos (skips videos and `*.album` folders), reads metadata, and makes one small working copy per photo.
- `rating.py`, `faces.py`, `junk.py` score photos, find duplicates and flag junk.
- `fillplan.py` lays pages out with slicing trees; `layouts.py` holds the crop model and classic templates.
- `project.py` reads and writes `album.json`, applies filters, re-flows pages while keeping edited ones, and recovers a project from a PDF.
- `compress.py` decides what is embedded for each photo (see [pdf-size.md](pdf-size.md)).
- `render.py` builds the HTML for WeasyPrint. `web/core.js` repeats the crop geometry so the editor preview matches the PDF (a test compares them).
- `editor.py` is the local server for the browser editor; `webapp.py` wraps it with sessions, uploads and cleanup for the online version.
