"""
PowerPoint chart generation using python-pptx library
"""

import tempfile
import logging
from typing import Dict, Any


def get_color_by_scheme(index, scheme='default'):
    """Get color from color scheme to match web app"""
    color_schemes = {
        'default': ['#2563eb', '#dc2626', '#059669', '#d97706', '#7c3aed', '#db2777', '#0891b2', '#65a30d', '#dc2626', '#9333ea'],
        'blue': ['#1e40af', '#3b82f6', '#60a5fa', '#93c5fd', '#dbeafe', '#1e3a8a', '#1d4ed8', '#2563eb', '#3b82f6', '#60a5fa'],
        'green': ['#166534', '#16a34a', '#22c55e', '#4ade80', '#86efac', '#14532d', '#15803d', '#16a34a', '#22c55e', '#4ade80'],
        'warm': ['#dc2626', '#ea580c', '#d97706', '#ca8a04', '#eab308', '#b91c1c', '#c2410c', '#b45309', '#a16207', '#a3a003'],
        'cool': ['#0891b2', '#0284c7', '#2563eb', '#7c3aed', '#c026d3', '#0e7490', '#0369a1', '#1d4ed8', '#6d28d9', '#a21caf'],
        'monochrome': ['#374151', '#4b5563', '#6b7280', '#9ca3af', '#d1d5db', '#1f2937', '#374151', '#4b5563', '#6b7280', '#9ca3af']
    }
    colors = color_schemes.get(scheme, color_schemes['default'])
    return colors[index % len(colors)]


def get_series_color(series_name, series_index, global_series_colors, color_scheme='default'):
    """Get color for a series, checking global_series_colors first, then falling back to color scheme"""
    if global_series_colors:
        # Look for matching series name in global_series_colors
        for series_color in global_series_colors:
            if series_color.get('name') == series_name:
                return series_color.get('color')

    # Fall back to color scheme
    return get_color_by_scheme(series_index, color_scheme)


def rgb_from_hex(hex_color: str) -> tuple:
    """Convert hex color to RGB tuple for python-pptx"""
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))


def create_powerpoint_with_charts(charts_data: Dict[str, Any], workspace_name: str) -> str:
    """Create PowerPoint file with professional charts using python-pptx"""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.enum.dml import MSO_THEME_COLOR

    logger = logging.getLogger(__name__)

    # Get font family from settings, default to 'Segoe UI'
    font_family = charts_data.get('metadata', {}).get('settings', {}).get('chart_font_family', 'inherit')
    # Convert 'inherit' to Segoe UI, or clean up the font string
    if font_family == 'inherit':
        font_family = 'Segoe UI'
    else:
        # Remove CSS fallback fonts (e.g., "Arial, sans-serif" -> "Arial")
        font_family = font_family.split(',')[0].strip().strip("'").strip('"')

    # Get text color from settings, default to '#333333'
    text_color_hex = charts_data.get('metadata', {}).get('settings', {}).get('chart_text_color', '#333333')
    text_color_r, text_color_g, text_color_b = rgb_from_hex(text_color_hex)

    # Get Express display type setting (percentage or count)
    express_display_type = charts_data.get('metadata', {}).get('settings', {}).get('express', {}).get('display_type', 'percentage')

    # Get global series colors if defined
    global_series_colors = charts_data.get('global_series_colors')

    # Create temporary file
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.pptx')
    temp_file.close()
    
    # Create presentation
    prs = Presentation()
    
    # Set slide size to widescreen (16:9)
    prs.slide_width = Inches(13.33)
    prs.slide_height = Inches(7.5)
    
    # Create title slide
    title_slide_layout = prs.slide_layouts[0]  # Title slide layout
    title_slide = prs.slides.add_slide(title_slide_layout)
    
    # Set title slide content
    title = title_slide.shapes.title
    subtitle = title_slide.placeholders[1]
    
    title.text = f"Survey Analysis Report"
    subtitle.text = f"{workspace_name}\nGenerated Charts and Data Visualization"
    
    # Style title slide
    title.text_frame.paragraphs[0].font.name = font_family
    title.text_frame.paragraphs[0].font.size = Pt(44)
    title.text_frame.paragraphs[0].font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)

    subtitle.text_frame.paragraphs[0].font.name = font_family
    subtitle.text_frame.paragraphs[0].font.size = Pt(24)
    subtitle.text_frame.paragraphs[0].font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)
    
    # Process each chart
    for chart_index, chart in enumerate(charts_data['charts']):
        logger.info(f'Creating PowerPoint chart {chart_index}: {chart}')
        try:
            # Check if this is a multi-series chart
            is_multi_series = chart.get('multi_series', False)
            series_data = chart.get('series', [])

            # Check if this is Express or Fluent Groups chart
            chart_type_name = chart.get('type', '')
            is_express_or_fluent = chart_type_name in ['express', 'express_group', 'fluent_groups', 'fluent_groups_combined']
            use_count_display = is_express_or_fluent and express_display_type == 'count'

            if is_multi_series and series_data:
                # Multi-series: use first series for labels
                chart_data = series_data[0].get('data', [])
            else:
                # Single-series
                chart_data = chart.get('data', [])

            if not chart_data:
                logger.warning(f'Skipping chart {chart_index}: No data')
                continue

            title = chart.get('title', f'Chart {chart_index + 1}')

            # Get chart configuration with proper defaults
            chart_configurations = charts_data.get('chart_configurations', {})
            if not chart_configurations:  # Check if empty dict {}
                chart_type = 'column'
                color_scheme = 'default'
            else:
                chart_config = chart_configurations.get(chart.get('variable'), {})
                chart_type = chart_config.get('type', 'column')
                color_scheme = chart_config.get('colorScheme', 'default')

            # Extract data
            if is_multi_series and series_data:
                # Multi-series data extraction
                labels = [str(item.get('label', '')) for item in chart_data]
                all_values = []  # Can be counts or percentages
                series_names = []
                for series in series_data:
                    series_names.append(series.get('name', ''))
                    series_chart_data = series.get('data', [])
                    if use_count_display:
                        series_values = [float(item.get('count', 0)) for item in series_chart_data]
                    else:
                        series_values = [float(item.get('percentage', 0)) for item in series_chart_data]
                    all_values.append(series_values)
                counts = None  # Not used for multi-series
                percentages = all_values[0] if all_values else []
            else:
                # Single-series data extraction
                labels = [str(item.get('label', '')) for item in chart_data]
                counts = [float(item.get('count', 0)) for item in chart_data]
                percentages = [float(item.get('percentage', 0)) for item in chart_data]
            
            # Skip if no valid data
            if not labels or all(p == 0 for p in percentages):
                logger.warning(f'Skipping chart {chart_index}: No valid data')
                continue
            
            # Create new slide for chart
            chart_slide_layout = prs.slide_layouts[6]  # Blank slide layout
            slide = prs.slides.add_slide(chart_slide_layout)
            
            # Add slide title with text wrapping support
            title_shape = slide.shapes.add_textbox(Inches(0.5), Inches(0.1), Inches(12.33), Inches(1.0))
            title_frame = title_shape.text_frame
            title_frame.text = title
            title_frame.word_wrap = True  # Enable word wrapping
            title_frame.auto_size = 1  # Auto-resize text frame to fit content
            
            title_paragraph = title_frame.paragraphs[0]
            title_paragraph.font.name = font_family
            title_paragraph.font.size = Pt(24)  # Slightly smaller to accommodate wrapping
            title_paragraph.font.bold = True
            title_paragraph.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)
            title_paragraph.alignment = PP_ALIGN.CENTER
            
            # Determine chart type for PowerPoint
            if chart_type == 'pie':
                # Pie charts don't support multi-series well
                if is_multi_series and series_data:
                    chart_type = 'column'  # Convert to column for multi-series
                    pptx_chart_type = XL_CHART_TYPE.COLUMN_CLUSTERED
                else:
                    pptx_chart_type = XL_CHART_TYPE.PIE
            else:  # bar, column, or default
                pptx_chart_type = XL_CHART_TYPE.COLUMN_CLUSTERED

            # Prepare chart data
            chart_data_obj = CategoryChartData()
            chart_data_obj.categories = labels

            if chart_type == 'pie' and not (is_multi_series and series_data):
                # For pie charts, use percentages (count display doesn't apply to pie charts)
                chart_data_obj.add_series('Percentage', percentages)
            elif is_multi_series and series_data:
                # Multi-series column chart
                for series_name, series_values in zip(series_names, all_values):
                    chart_data_obj.add_series(series_name, series_values)
            else:
                # Single-series bar/column charts
                series_name = 'Count (n)' if use_count_display else 'Percentage (%)'
                values_to_use = counts if use_count_display else percentages
                chart_data_obj.add_series(series_name, values_to_use)
            
            # Add chart to slide (adjusted position for wrapped titles)
            chart_left = Inches(1)
            chart_top = Inches(1.4)  # Moved down slightly for wrapped titles
            chart_width = Inches(8)
            chart_height = Inches(4.8)  # Slightly smaller to accommodate title space
            
            graphic_frame = slide.shapes.add_chart(
                pptx_chart_type, chart_left, chart_top, chart_width, chart_height, chart_data_obj
            )
            
            chart = graphic_frame.chart
            
            # Apply color scheme to chart
            if chart_type == 'pie' and not (is_multi_series and series_data):
                # Style pie chart (single-series only)
                if hasattr(chart, 'series') and len(chart.series) > 0:
                    series = chart.series[0]
                    for i, point in enumerate(series.points):
                        color_hex = get_color_by_scheme(i, color_scheme)
                        r, g, b = rgb_from_hex(color_hex)
                        point.format.fill.solid()
                        point.format.fill.fore_color.rgb = RGBColor(r, g, b)

                        # Add data labels with percentages (whole numbers)
                        point.data_label.has_text_frame = True
                        point.data_label.text_frame.text = f"{percentages[i]:.0f}%"
                        point.data_label.font.name = font_family
                        point.data_label.font.size = Pt(11)
                        point.data_label.font.bold = True
                        point.data_label.font.color.rgb = RGBColor(255, 255, 255)

                # Show legend for pie charts
                chart.has_legend = True
                chart.legend.position = 2  # Bottom
                chart.legend.font.name = font_family
                chart.legend.font.size = Pt(10)

            else:
                # Style bar/column chart
                if hasattr(chart, 'series') and len(chart.series) > 0:
                    if is_multi_series and series_data:
                        # Multi-series column chart - color each series differently
                        for series_idx, series in enumerate(chart.series):
                            series_name = series_names[series_idx] if series_idx < len(series_names) else f'Series {series_idx+1}'
                            color_hex = get_series_color(series_name, series_idx, global_series_colors, color_scheme)
                            r, g, b = rgb_from_hex(color_hex)

                            # Apply color to all points in this series
                            for point in series.points:
                                point.format.fill.solid()
                                point.format.fill.fore_color.rgb = RGBColor(r, g, b)

                            # Add data labels
                            series.has_data_labels = True
                            data_labels = series.data_labels
                            data_labels.font.name = font_family
                            data_labels.font.size = Pt(10)
                            data_labels.font.bold = True
                            data_labels.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)

                            # Format each data label
                            series_values = all_values[series_idx]
                            for i, point in enumerate(series.points):
                                if hasattr(point, 'data_label'):
                                    point.data_label.has_text_frame = True
                                    label_text = f"{int(series_values[i])}" if use_count_display else f"{series_values[i]:.0f}%"
                                    point.data_label.text_frame.text = label_text

                        # Show legend for multi-series
                        chart.has_legend = True
                        chart.legend.position = 2  # Bottom
                        chart.legend.font.name = font_family
                        chart.legend.font.size = Pt(10)
                    else:
                        # Single-series column chart - color each bar differently
                        series = chart.series[0]

                        # Apply different colors to each bar based on color scheme
                        for i, point in enumerate(series.points):
                            color_hex = get_color_by_scheme(i, color_scheme)
                            r, g, b = rgb_from_hex(color_hex)
                            point.format.fill.solid()
                            point.format.fill.fore_color.rgb = RGBColor(r, g, b)

                        # Add data labels with percentages on top of bars
                        series.has_data_labels = True
                        data_labels = series.data_labels
                        data_labels.font.name = font_family
                        data_labels.font.size = Pt(11)
                        data_labels.font.bold = True
                        data_labels.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)

                        # Format each data label to show count or percentage
                        for i, point in enumerate(series.points):
                            if hasattr(point, 'data_label'):
                                point.data_label.has_text_frame = True
                                if use_count_display:
                                    point.data_label.text_frame.text = f"{int(counts[i])}"
                                else:
                                    point.data_label.text_frame.text = f"{percentages[i]:.0f}%"
                
                # Style axes
                category_axis = chart.category_axis
                category_axis.has_title = False  # Remove "Responses" from x-axis
                
                value_axis = chart.value_axis
                value_axis.has_title = True
                ylabel = "Count (n)" if use_count_display else "Percentage (%)"
                value_axis.axis_title.text_frame.text = ylabel
                value_axis.axis_title.text_frame.paragraphs[0].font.name = font_family
                value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(12)
                value_axis.axis_title.text_frame.paragraphs[0].font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)

                # Set dynamic axis scaling based on data
                if use_count_display:
                    # For count display, scale based on count values
                    if counts:
                        max_count = max(counts)
                        # Add 20% padding and round up to nearest nice number
                        padded_max = max_count * 1.2
                        axis_max = int(((padded_max // 10) + 1) * 10)  # Round up to nearest 10

                        value_axis.maximum_scale = axis_max
                        value_axis.minimum_scale = 0
                        value_axis.major_unit = max(1, axis_max // 10)  # Dynamic increments
                else:
                    # For percentage display, capped at 100
                    if percentages:
                        max_percentage = max(percentages)
                        # Add 20% padding and round up to nearest 10
                        padded_max = max_percentage * 1.2
                        axis_max = min(100, ((padded_max // 10) + 1) * 10)  # Cap at 100
                        # Minimum axis should be at least 20 for readability
                        axis_max = max(20, axis_max)

                        value_axis.maximum_scale = axis_max
                        value_axis.minimum_scale = 0
                        value_axis.major_unit = 10  # Increments of 10 (0, 10, 20, 30, etc.)
                
                # Remove horizontal gridlines for cleaner appearance
                value_axis.has_major_gridlines = False
                
                # Hide legend for single series
                chart.has_legend = False
            
            # Add "Responses" title above the table (adjusted for wrapped chart titles)
            table_title_left = Inches(9.5)
            table_title_top = Inches(1.4)
            table_title_shape = slide.shapes.add_textbox(table_title_left, table_title_top, Inches(3.5), Inches(0.3))
            table_title_frame = table_title_shape.text_frame
            table_title_frame.text = "Responses"
            table_title_paragraph = table_title_frame.paragraphs[0]
            table_title_paragraph.font.name = font_family
            table_title_paragraph.font.size = Pt(14)
            table_title_paragraph.font.bold = True
            table_title_paragraph.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)
            table_title_paragraph.alignment = PP_ALIGN.CENTER
            
            # Add data table on the right side with dynamic height
            table_left = Inches(9.5)
            table_top = Inches(1.8)  # Adjusted for new positioning
            table_width = Inches(3.5)

            if is_multi_series and series_data:
                # Multi-series table
                rows = len(chart_data) + 1  # +1 for header (no total row)
                cols = len(series_data) + 1  # +1 for label column

                # Calculate table height
                row_height = 0.35
                table_height = max(Inches(1), Inches(rows * row_height))

                table_shape = slide.shapes.add_table(rows, cols, table_left, table_top, table_width, table_height)
                table = table_shape.table

                # Set table style
                table_shape.table.table_style = 'MediumStyle1-Accent1'

                # Header row
                header_cells = table.rows[0].cells
                header_cells[0].text = "Response"
                for i, series_name in enumerate(series_names):
                    header_cells[i + 1].text = series_name

                # Style header (keep blue background with white text for contrast)
                for cell in header_cells:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor(31, 71, 136)  # Blue background for header
                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.name = font_family
                        paragraph.font.color.rgb = RGBColor(255, 255, 255)  # White text for contrast
                        paragraph.font.bold = True
                        paragraph.font.size = Pt(10)
                        paragraph.alignment = PP_ALIGN.CENTER

                # Build label_data map
                label_data = {}
                for data_point in chart_data:
                    label = str(data_point.get('label', ''))
                    label_data[label] = []

                for series in series_data:
                    series_chart_data = series.get('data', [])
                    for data_point in series_chart_data:
                        label = str(data_point.get('label', ''))
                        if label in label_data:
                            percentage = data_point.get('percentage', 0)
                            label_data[label].append(f"{float(percentage):.0f}%")

                # Data rows
                for i, (label, percentages_list) in enumerate(label_data.items()):
                    row_cells = table.rows[i + 1].cells
                    row_cells[0].text = label
                    for j, percentage_text in enumerate(percentages_list):
                        row_cells[j + 1].text = percentage_text
            else:
                # Single-series table
                # Detect if this is a multiple select question
                total_percentage = sum(float(item.get('percentage', 0)) for item in chart_data)
                is_multiple_select = (abs(total_percentage - 100) > 5) or 'brand_awareness' in title.lower() or 'select all' in title.lower() or 'multiple' in title.lower()

                # Calculate rows needed and dynamic height (add 1 for total row)
                rows = len(chart_data) + 2  # +1 for header, +1 for total
                cols = 3  # Label, Count, Percentage

                # Calculate table height based on number of rows (header + data rows)
                # Each row is approximately 0.35 inches, with minimum height of 1 inch
                row_height = 0.35
                table_height = max(Inches(1), Inches(rows * row_height))

                table_shape = slide.shapes.add_table(rows, cols, table_left, table_top, table_width, table_height)
                table = table_shape.table

                # Set table style
                table_shape.table.table_style = 'MediumStyle1-Accent1'

                # Header row
                header_cells = table.rows[0].cells
                header_cells[0].text = "Response"
                header_cells[1].text = "Count"
                header_cells[2].text = "Percentage"

                # Style header (keep blue background with white text for contrast)
                for cell in header_cells:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor(31, 71, 136)  # Blue background for header
                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.name = font_family
                        paragraph.font.color.rgb = RGBColor(255, 255, 255)  # White text for contrast
                        paragraph.font.bold = True
                        paragraph.font.size = Pt(10)
                        paragraph.alignment = PP_ALIGN.CENTER

                # Data rows
                for i, item in enumerate(chart_data):
                    row_cells = table.rows[i + 1].cells
                    row_cells[0].text = str(item.get('label', ''))
                    row_cells[1].text = str(int(float(item.get('count', 0))))
                    row_cells[2].text = f"{float(item.get('percentage', 0)):.0f}%"
                
                # Style data cells
                for j, cell in enumerate(row_cells):
                    # Alternate row colors
                    if i % 2 == 0:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = RGBColor(248, 249, 250)  # Light gray

                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.name = font_family
                        paragraph.font.size = Pt(9)
                        paragraph.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)
                        if is_multi_series and series_data:
                            # For multi-series, center align all series columns (skip label column)
                            if j > 0:
                                paragraph.alignment = PP_ALIGN.CENTER
                        else:
                            # For single-series, center align count and percentage columns
                            if j > 0:
                                paragraph.alignment = PP_ALIGN.CENTER

            # Add total row only for single-series (multi-series charts don't have totals)
            if not (is_multi_series and series_data):
                total_row_index = len(chart_data) + 1
                total_cells = table.rows[total_row_index].cells
                total_cells[0].text = "Total"

                # Calculate totals
                total_count = sum(int(float(item.get('count', 0))) for item in chart_data)
                total_cells[1].text = str(total_count)

                # For multiple select questions, leave percentage blank
                if is_multiple_select:
                    total_cells[2].text = "-"
                else:
                    total_cells[2].text = f"{total_percentage:.0f}%"

                # Style total row with bold font and different background
                for j, cell in enumerate(total_cells):
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor(230, 230, 230)  # Light gray background
                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.name = font_family
                        paragraph.font.size = Pt(9)
                        paragraph.font.bold = True
                        paragraph.font.color.rgb = RGBColor(text_color_r, text_color_g, text_color_b)
                        if j > 0:  # Center align count and percentage columns
                            paragraph.alignment = PP_ALIGN.CENTER

            # Adjust column widths
            if is_multi_series and series_data:
                # Multi-series: Label column + series columns
                num_series = len(series_data)
                label_width = Inches(1.5)  # Label column
                series_width = Inches(3.0 / num_series)  # Distribute remaining width among series

                table.columns[0].width = label_width
                for i in range(num_series):
                    table.columns[i + 1].width = series_width
            else:
                # Single-series: Label, Count, Percentage
                table.columns[0].width = Inches(1.8)  # Response column wider
                table.columns[1].width = Inches(0.8)  # Count column
                table.columns[2].width = Inches(0.9)  # Percentage column
            
        except Exception as e:
            logger.error(f'Error creating PowerPoint chart {chart_index}: {str(e)}')
            import traceback
            traceback.print_exc()
            continue
    
    # Save presentation
    try:
        prs.save(temp_file.name)
        logger.info(f'PowerPoint presentation saved successfully to {temp_file.name}')
    except Exception as save_error:
        logger.error(f'Error saving PowerPoint presentation: {save_error}')
        raise
    
    return temp_file.name