# Complete Column — Full Water-Column ADCP Studies
Desktop app for building a complete water-column current dataset from several Nortek ADCPs deployed on one mooring (up- and/or down-looking, different models and raw formats). It places each instrument at its depth, helps align their cells, combines the selected cells into a single dataset and exports it in the raw Excel format loaded for preprocessing by the companion CDP (Current Data Processing) app.

<img src="app.png" width="952" height="501">

## Features
- Load raw data from Nortek ADCPs: MATLAB (`.mat`) exports, Nortek text exports (`.hdr`/`.prf`/`.wpr`) and Excel, including consecutive numbered files concatenated into one deployment. Each instrument is tagged with its orientation and model (Aquadopp profiler, Aquadopp Z-Cell, AWAC, Signature).
- Mooring schematic at the moment of maximum depth of the deepest ADCP: instrument images, blanking, cell centers and boundaries, the estimated surface, and a distance-from-the-deepest-ADCP axis as an alignment reference. Coverage gaps in the water column are flagged when data is loaded.
- Z-Cell support: the first cell (horizontal beams at the instrument level) is placed correctly and the Z-Cell boundary is drawn through the instrument.
- Cell alignment between ADCPs by shifting cell centers up to half a cell, with aligned cells marked in green and alignment gaps between consecutive instruments shaded and labeled with the gap size.
- Shaded side-lobe zone near the surface (10 % of the depth of the shallowest up-looking ADCP) as a guide for the cells to remove later in CDP.
- Heatmaps of every ADCP alongside the combined water column, for any loaded dataset (velocity, direction, ENU, beam velocity, signal strength, correlation).
- Cell selection with Auto-select (closest transducer, no overlap) or per-ADCP cell ranges, then "Set unified dataset" to freeze the combination and clean up the schematic.
- Export the combined dataset to `{name}_raw_complete.xlsx` (one sheet per dataset plus auxiliary sensor data, referenced to the deepest ADCP) together with `{name}_schematic.png`, in English or Spanish.

## Requirements
- Python 3.10+
- See `requirements.txt` (`numpy`, `pandas`, `matplotlib`, `scipy`, `openpyxl`, `pillow`)
- A desktop environment with Tkinter (included with most standard Python installs on Windows)

## Setup
```powershell
cd "path\to\complete-column"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python CC.py
```
