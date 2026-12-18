# Boundary data

## delhi_wards_2022.geojson

Delhi municipal boundaries after the 2022 MCD delimitation: the 250 MCD wards, plus
NDMC and Delhi Cantonment as one area each (252 features).

- Original source: GSDL (Geospatial Delhi Ltd), Government of NCT of Delhi
- Downloaded from: bharatlas, https://bharatlas.com/view/wards_delhi
  (file: https://data.bharatlas.com/admin/wards-delhi/wards_delhi.3d7daf2c.geojson)
- Downloaded: 2026-12-18
- Licence: CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/)
- Attribution: "Ward boundaries: GSDL, via bharatlas, CC-BY-4.0"
- SHA-256: `45432969efed241815286079998c52b16f430022ac31cf48f8014d0d8202d302`
- CRS: WGS84 (EPSG:4326)

A copy is kept in the repo because the earlier OpenCity copy was taken down.

### Fields used

| Field | Meaning |
|---|---|
| `Ward_No`, `WardName` | MCD ward number (1-250) and name; empty for NDMC and the cantonment |
| `Zone2022` | MCD zone (12 zones), or `NEW DELHI` / `DELHI CANTT` |
| `AC_No`, `AC_Name` | Assembly constituency |
| `TotalPop` | Ward population; empty for NDMC and the cantonment |
| `local_body` | `Municipal Corporation of Delhi`, `New Delhi Municipal Council` or `Delhi Cantonment Board` |

### Known issues (checked 2026-12-18)

- Ward 56 (Shalimar Bagh-B) has a ring self-intersection; `make_valid` fixes it with no
  change in area. The import repairs invalid shapes and logs them.
- `Dist_Name` is empty for every feature, so districts are not taken from this file.
