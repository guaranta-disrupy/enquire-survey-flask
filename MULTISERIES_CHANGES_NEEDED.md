# Multi-Series Chart Support - Changes Needed

## Excel (✅ COMPLETED)
- Added multi-series detection and data table generation
- Updated chart creation to handle multiple series with proper colors
- Modified total row to skip for multi-series charts
- Converted pie charts to column charts for multi-series data

## PDF Generator Changes Needed

### 1. Data Extraction (around line 120-140)
**Current:**
```python
chart_data = chart.get('data', [])
labels = [str(item.get('label', '')) for item in chart_data]
percentages = [float(item.get('percentage', 0)) for item in chart_data]
```

**Change to:**
```python
is_multi_series = chart.get('multi_series', False)
series_data = chart.get('series', [])

if is_multi_series and series_data:
    # Use first series for labels
    chart_data = series_data[0].get('data', [])
    labels = [str(item.get('label', '')) for item in chart_data]
    # Build multiple percentage arrays, one per series
    all_percentages = []
    series_names = []
    for series in series_data:
        series_names.append(series.get('name', ''))
        series_percentages = [float(item.get('percentage', 0)) for item in series.get('data', [])]
        all_percentages.append(series_percentages)
else:
    chart_data = chart.get('data', [])
    labels = [str(item.get('label', '')) for item in chart_data]
    percentages = [float(item.get('percentage', 0)) for item in chart_data]
```

### 2. Chart Creation for Bar/Column (around line 172-190)
**Add after single-series bar chart code:**
```python
if is_multi_series and series_data:
    # Multi-series bar chart
    x = np.arange(len(labels))
    width = 0.8 / len(series_data)  # Dynamic width based on series count

    for i, (series_percentages, series_name) in enumerate(zip(all_percentages, series_names)):
        offset = (i - len(series_data)/2 + 0.5) * width
        color = get_color_by_scheme(i, color_scheme)
        bars = ax.bar(x + offset, series_percentages, width,
                     label=series_name, color=color, alpha=0.85)

        # Add value labels
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height,
                   f'{height:.0f}%', ha='center', va='bottom', fontsize=9)

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=45, ha='right')
    ax.legend(loc='upper right')
```

### 3. Data Table Generation (around line 240-260)
**Change table data collection:**
```python
if is_multi_series and series_data:
    # Multi-series table
    table_data = [['Label'] + series_names]
    # Build label_data map
    label_data = {}
    for data_point in chart_data:
        label = data_point.get('label', '')
        label_data[label] = []

    for series in series_data:
        series_chart_data = series.get('data', [])
        for data_point in series_chart_data:
            label = data_point.get('label', '')
            if label in label_data:
                label_data[label].append(f"{data_point.get('percentage', 0):.1f}%")

    for label, percentages_list in label_data.items():
        table_data.append([label] + percentages_list)
else:
    # Single-series table (existing code)
    table_data = [['Label', 'Count', 'Percentage']]
    ...
```

## PPT Generator Changes Needed

### 1. Data Extraction (around line 80-100)
**Same as PDF changes above** - detect multi-series and extract data

### 2. Chart Data Addition (around line 120-150)
**Add after single-series column chart code:**
```python
if is_multi_series and series_data:
    # Multi-series column chart
    chart_data_obj = CategoryChartData()
    chart_data_obj.categories = labels

    for series in series_data:
        series_name = series.get('name', '')
        series_percentages = [float(item.get('percentage', 0)) for item in series.get('data', [])]
        chart_data_obj.add_series(series_name, series_percentages)
```

### 3. Data Table Generation (around line 200-220)
**Same table changes as PDF**

### 4. Color Application
**Add after chart creation:**
```python
if is_multi_series and series_data:
    for i, series in enumerate(chart.chart.series):
        color = get_color_by_scheme(i, color_scheme)
        fill = series.format.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(
            int(color[1:3], 16),
            int(color[3:5], 16),
            int(color[5:7], 16)
        )
```

---

## Key Points for All Generators

1. **Detect multi-series**: Check `chart.get('multi_series', False)` and `chart.get('series', [])`
2. **Extract series data**: Loop through `series` array to get each series name and data
3. **Create grouped/stacked charts**: Use appropriate charting library methods for multiple series
4. **Apply colors**: Each series gets a different color from the color scheme
5. **Update data tables**: Show series names as columns instead of count/percentage
6. **Skip total rows**: Multi-series don't have totals (comparisons, not aggregates)
7. **Show legend**: Always show legend for multi-series charts

Would you like me to implement these changes to pdf_generator.py and pptx_generator.py?
