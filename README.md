# Sea Project Analyzer

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-150458?logo=pandas&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3F4F75?logo=plotly&logoColor=white)

**Sea Project Analyzer** is a web-based Automated Exploratory Data Analysis (EDA) tool built with Python, FastAPI, and Pandas. 

The project was developed to automate the initial stages of data exploration while enforcing basic statistical constraints. It parses uploaded datasets to infer column types, computes baseline descriptive statistics, and generates interactive Plotly visualizations.

A core focus of the backend logic is preventing statistically invalid operations. For instance, the system explicitly restricts Pearson correlation calculations to parsed numeric and boolean types, filtering out nominal text and inferred identifiers (e.g., ZIP codes or IDs) to avoid generating spurious correlations.

Regarding data handling, the architecture is designed to be ephemeral. Uploaded files and generated reports are stored temporarily in a local SQLite database and are automatically purged by a time-and-size-based garbage collection script to prevent server clutter.

---

## Key Features & Engineering Highlights

### 1. Robust Statistical Engine
The backend engine leverages `pandas` and `numpy` to calculate a comprehensive suite of metrics tailored to each inferred data type:
* **Numeric:** Mean, Median, Min/Max, Standard Deviation, Variance, Quartiles (Q1, Q3), 95th Percentile, Interquartile Range (IQR) for Outliers, Skewness, Kurtosis, Coefficient of Variation, plus Zero, Positive, and Negative value counts.
* **Boolean:** Strict validation pipeline ensuring exactly two boolean terms are present, calculating the absolute True and False counts.
* **Categorical:** Most frequent class, Top N values (including absolute counts and percentage shares), and Entropy to measure data diversity and predictability.
* **Text:** Average character length, Min/Max character lengths, and Average word count designed for free-text analysis.
* **Date:** Earliest date, Latest date, and Total date span (measured in days).

### 2. Smart Type Inference & ID Masking
The system scans incoming datasets and automatically classifies columns. It is able to detect Identifier columns (e.g., UUIDs, SSNs, random keys). These columns are automatically moved to a "hidden drawer" in the UI to prevent them from skewing the statistical distributions and cluttering the correlation matrix.

### 3. Interactive & Responsive Visualizations
Powered by **Plotly.js**, the frontend renders on-demand:
* Binned Histograms
* Boxplots (Pre-computed in the backend to save browser memory on large datasets)
* Scatter Plots (via interactive correlation tables)
* Global Heatmap (Pearson Correlation) for Numeric and Boolean columns
* *UI Note:* The application features asynchronous DOM manipulation and seamlessly supports Dark/Light mode integration.

### 4. Privacy features
Built with data security in mind, the system uses a hybrid cleanup mechanism in `report_store.py`: 
* **Time-based Purge:** Every time a new report is generated, the system queries and deletes reports older than 1 hour from both the SQLite database and the `data_store` filesystem directory.
* **Size-based Limit:** The database strictly retains only the 1000 most recent records, automatically removing excess database rows and associated physical `.parquet` files.

---

## Tech Stack

* **Backend:** Python, FastAPI, SQLite
* **Data Processing:** Pandas, NumPy
* **Frontend:** HTML5, CSS3 (Utility-first approach), Vanilla JavaScript
* **Data Visualization:** Plotly.js
* **Reporting:** ReportLab (for automated PDF summaries)

---

## How to Run Locally

1. Clone the repository and navigate to the project directory:
   ```bash
   git clone [https://github.com/dvkjain/sea-project-analyzer.git](https://github.com/dvkjain/sea-project-analyzer.git)
   cd sea-project-analyzer
   ```

2. Install the required dependencies:

   ```bash
    pip install -r requirements.txt
   ```
3. Start the FastAPI server:

   ```bash
    uvicorn main:app --reload
   ```
---

## Running Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests in `tests/test_app.py` upload a sample dataset and go through every page, a type change and the PDF export. They store their reports in a temporary folder, not in the project.

---

## Link for Online Access
Access the site in a hosted platform with the following link:

https://sea-analyzer.onrender.com