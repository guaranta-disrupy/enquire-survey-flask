"""
Excel chart generation using xlsxwriter library
"""

import tempfile
import logging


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


def create_excel_with_charts_xlsxwriter(charts_data: list, workspace_name: str):
    """Create Excel file with native charts using xlsxwriter with professional styling"""
    import xlsxwriter

    logger = logging.getLogger(__name__)

    # Create temporary file
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx')
    temp_file.close()

    # Get font family from settings, default to 'Segoe UI'
    font_family = charts_data.get('metadata', {}).get('settings', {}).get('chart_font_family', 'inherit')
    # Convert 'inherit' to Segoe UI for Excel, or clean up the font string
    if font_family == 'inherit':
        font_family = 'Segoe UI'
    else:
        # Remove CSS fallback fonts (e.g., "Arial, sans-serif" -> "Arial")
        font_family = font_family.split(',')[0].strip().strip("'").strip('"')

    # Get text color from settings, default to '#333333'
    text_color = charts_data.get('metadata', {}).get('settings', {}).get('chart_text_color', '#333333')

    # Get Express display type setting (percentage or count)
    express_display_type = charts_data.get('metadata', {}).get('settings', {}).get('express', {}).get('display_type', 'percentage')

    # Get global series colors if defined
    global_series_colors = charts_data.get('global_series_colors')

    # Create workbook and worksheet with options
    workbook = xlsxwriter.Workbook(temp_file.name, {'strings_to_urls': False})
    worksheet = workbook.add_worksheet('Survey_Charts')

    # Define formats with professional styling
    title_format = workbook.add_format({
        'bold': True,
        'font_size': 16,
        'font_color': text_color,
        'align': 'center',
        'valign': 'vcenter',
        'font_name': font_family
    })
    
    header_format = workbook.add_format({
        'bold': True,
        'font_color': '#FFFFFF',
        'bg_color': '#1F4788',
        'align': 'center',
        'valign': 'vcenter',
        'border': 1,
        'border_color': '#CCCCCC',
        'font_name': font_family,
        'font_size': 11
    })

    data_format = workbook.add_format({
        'border': 1,
        'border_color': '#E1E1E1',
        'font_name': font_family,
        'font_size': 10
    })

    # Separate formats for count (whole numbers) and percentage (decimals)
    count_format = workbook.add_format({
        'align': 'center',
        'border': 1,
        'border_color': '#E1E1E1',
        'font_name': font_family,
        'font_size': 10,
        'num_format': '0'  # Whole numbers for count
    })

    percentage_format = workbook.add_format({
        'align': 'center',
        'border': 1,
        'border_color': '#E1E1E1',
        'font_name': font_family,
        'font_size': 10,
        'num_format': '0.0'  # One decimal for percentage
    })
    
    # Set up layout parameters
    charts_per_row = 1
    data_width = 6
    chart_width = 16
    row_spacing = 1  # Minimal spacing between charts
    current_row = 0
    
    for chart_index, chart in enumerate(charts_data['charts']):
        logger.info(f'Creating chart {chart_index} with xlsxwriter: {chart}')
        try:
            # Get chart configuration for color scheme with proper defaults
            chart_configurations = charts_data.get('chart_configurations', {})
            if not chart_configurations:  # Check if empty dict {}
                # If chart_configurations is empty, use defaults
                chart_type = 'column'
                color_scheme = 'default'
            else:
                chart_config = chart_configurations.get(chart.get('variable'), {})
                chart_type = chart_config.get('type', 'column')
                color_scheme = chart_config.get('colorScheme', 'default')
            
            # Calculate dynamic chart height early for positioning
            title = chart.get('title', 'Chart')
            # For multi-series, get data from first series; for single-series, from chart directly
            is_multi_series_check = chart.get('multi_series', False)
            series_data_check = chart.get('series', [])
            if is_multi_series_check and series_data_check:
                chart_data = series_data_check[0].get('data', [])
            else:
                chart_data = chart.get('data', [])
            title_lines = len(title) // 50 + 1  # Estimate title lines (50 chars per line)
            data_rows = len(chart_data)

            logger.info(f'data_rows: {data_rows}')
            
            # Calculate positioning rows: must fit both data table and chart visual
            # Data table height: title(1) + gap(1) + header(1) + data_rows + total_row(1) = data_rows + 4
            data_table_rows = data_rows + 4

            # Chart visual height in rows (~20px per Excel row, matching dynamic_height calculated later)
            title_px = 45 + (title_lines - 1) * 30
            legend_px = 60 if chart_type == 'pie' else 0
            chart_visual_px = min(900, max(250, title_px + legend_px + (data_rows * 25) + 100))
            chart_visual_rows = int(chart_visual_px / 20) + 1

            # Use whichever is taller: data table or chart visual
            chart_height_excel_rows = max(data_table_rows, chart_visual_rows)
            
            # Set position for this chart
            start_row = current_row
            start_col = 0
            
            # Update current_row for next chart
            current_row = start_row + chart_height_excel_rows + row_spacing
            
            # Add chart title
            worksheet.merge_range(start_row, start_col, start_row, start_col + data_width + chart_width - 1, title, title_format)

            # Check if this is a multi-series chart
            is_multi_series = chart.get('multi_series', False)
            series_data = chart.get('series', [])

            # Check if this is Express or Fluent Groups chart
            chart_type_name = chart.get('type', '')
            is_express_or_fluent = chart_type_name in ['express', 'express_group', 'fluent_groups', 'fluent_groups_combined']
            use_count_display = is_express_or_fluent and express_display_type == 'count'

            # Add data headers
            header_row = start_row + 2

            if is_multi_series and series_data:
                # Multi-series: Label, then each series name
                worksheet.write(header_row, start_col, "Label", header_format)
                for i, series in enumerate(series_data):
                    col = start_col + 1 + i
                    series_name = series.get('name', f'Series {i+1}')
                    # Use count or percentage based on setting
                    if use_count_display:
                        worksheet.write(header_row, col, f"{series_name} (n)", header_format)
                    else:
                        worksheet.write(header_row, col, f"{series_name} (%)", header_format)
            else:
                # Single-series: Label, Count, Percentage (or just Count if count display)
                worksheet.write(header_row, start_col, "Label", header_format)
                if use_count_display:
                    worksheet.write(header_row, start_col + 1, "Count", header_format)
                else:
                    worksheet.write(header_row, start_col + 1, "Count", header_format)
                    worksheet.write(header_row, start_col + 2, "Percentage (%)", header_format)

            # Add chart data
            data_start_row = header_row + 1
            chart_data = chart.get('data', []) if not is_multi_series else (series_data[0].get('data', []) if series_data else [])
            
            # Add alternating row colors for better readability
            alt_format = workbook.add_format({
                'border': 1,
                'border_color': '#E1E1E1',
                'bg_color': '#F8F9FA',
                'font_name': font_family,
                'font_size': 10
            })

            alt_count_format = workbook.add_format({
                'align': 'center',
                'border': 1,
                'border_color': '#E1E1E1',
                'bg_color': '#F8F9FA',
                'font_name': font_family,
                'font_size': 10,
                'num_format': '0'  # Whole numbers for count
            })

            alt_percentage_format = workbook.add_format({
                'align': 'center',
                'border': 1,
                'border_color': '#E1E1E1',
                'bg_color': '#F8F9FA',
                'font_name': font_family,
                'font_size': 10,
                'num_format': '0.0'  # One decimal for percentage
            })
            
            # Detect if this is a multiple select question
            total_percentage = sum(float(data_point.get('percentage', 0)) for data_point in chart_data)
            is_multiple_select = (abs(total_percentage - 100) > 5) or 'brand_awareness' in title.lower() or 'select all' in title.lower() or 'multiple' in title.lower()

            if is_multi_series and series_data:
                # Multi-series data table
                # Build a map of label -> percentages for each series
                label_data = {}
                for data_point in chart_data:
                    label = data_point.get('label', '')
                    label_data[label] = {}

                for series_idx, series in enumerate(series_data):
                    series_chart_data = series.get('data', [])
                    for data_point in series_chart_data:
                        label = data_point.get('label', '')
                        if label not in label_data:
                            label_data[label] = {}
                        # Store both count and percentage
                        if use_count_display:
                            label_data[label][series_idx] = int(float(data_point.get('count', 0)))
                        else:
                            label_data[label][series_idx] = data_point.get('percentage', 0)

                # Write data rows
                for i, label in enumerate(label_data.keys()):
                    data_row = data_start_row + i
                    row_format = alt_format if i % 2 == 1 else data_format
                    row_count_format = alt_count_format if i % 2 == 1 else count_format
                    row_percentage_format = alt_percentage_format if i % 2 == 1 else percentage_format

                    worksheet.write(data_row, start_col, label, row_format)
                    for series_idx in range(len(series_data)):
                        col = start_col + 1 + series_idx
                        value = label_data[label].get(series_idx, 0)
                        # Use appropriate format based on display type
                        if use_count_display:
                            worksheet.write(data_row, col, value, row_count_format)
                        else:
                            worksheet.write(data_row, col, value, row_percentage_format)
            else:
                # Single-series data table
                for i, data_point in enumerate(chart_data):
                    data_row = data_start_row + i
                    row_format = alt_format if i % 2 == 1 else data_format
                    row_count_format = alt_count_format if i % 2 == 1 else count_format
                    row_percentage_format = alt_percentage_format if i % 2 == 1 else percentage_format

                    worksheet.write(data_row, start_col, data_point.get('label', ''), row_format)
                    if use_count_display:
                        # Only show count column
                        worksheet.write(data_row, start_col + 1, int(float(data_point.get('count', 0))), row_count_format)
                    else:
                        # Show both count and percentage columns
                        worksheet.write(data_row, start_col + 1, int(float(data_point.get('count', 0))), row_count_format)
                        worksheet.write(data_row, start_col + 2, data_point.get('percentage', 0), row_percentage_format)
            
            # Add total row (only for single-series)
            if chart_data and not is_multi_series:
                total_row = data_start_row + len(chart_data)

                # Create total row format with bold font and background
                total_format = workbook.add_format({
                    'bold': True,
                    'border': 1,
                    'border_color': '#E1E1E1',
                    'bg_color': '#E6E6E6',
                    'font_name': font_family,
                    'font_size': 10,
                    'font_color': text_color
                })

                total_count_format = workbook.add_format({
                    'align': 'center',
                    'bold': True,
                    'border': 1,
                    'border_color': '#E1E1E1',
                    'bg_color': '#E6E6E6',
                    'font_name': font_family,
                    'font_size': 10,
                    'font_color': text_color,
                    'num_format': '0'  # Whole numbers for count
                })

                total_percentage_format = workbook.add_format({
                    'align': 'center',
                    'bold': True,
                    'border': 1,
                    'border_color': '#E1E1E1',
                    'bg_color': '#E6E6E6',
                    'font_name': font_family,
                    'font_size': 10,
                    'font_color': text_color,
                    'num_format': '0.0'  # One decimal for percentage
                })

                # Calculate totals
                total_count = sum(int(float(data_point.get('count', 0))) for data_point in chart_data)

                worksheet.write(total_row, start_col, 'Total', total_format)
                worksheet.write(total_row, start_col + 1, total_count, total_count_format)

                # For multiple select questions, leave percentage blank
                if is_multiple_select:
                    worksheet.write(total_row, start_col + 2, '-', total_format)
                else:
                    worksheet.write(total_row, start_col + 2, total_percentage, total_percentage_format)
            
            if chart_data:  # Only create chart if there's data
                # Create chart based on type with color scheme
                if chart_type == 'pie':
                    # Pie charts don't support multi-series well, so convert to column for multi-series
                    if is_multi_series and series_data:
                        chart_type = 'column'
                    else:
                        excel_chart = workbook.add_chart({'type': 'pie'})

                        # Configure data series for pie chart with color scheme
                        colors_for_chart = [get_color_by_scheme(i, color_scheme) for i in range(len(chart_data))]
                        excel_chart.add_series({
                            'name': 'Survey Data',
                            'categories': ['Survey_Charts', data_start_row, start_col, data_start_row + len(chart_data) - 1, start_col],
                            'values': ['Survey_Charts', data_start_row, start_col + 2, data_start_row + len(chart_data) - 1, start_col + 2],
                            'data_labels': {
                                'percentage': True,
                                'font': {'name': font_family, 'size': 9, 'color': text_color},
                                'position': 'best_fit',
                                'num_format': '0'  # Whole numbers for chart labels
                            },
                            'points': [
                                {'fill': {'color': colors_for_chart[i]}} for i in range(len(chart_data))
                            ]
                        })

                        # Use default flat 2D pie chart styling (no style applied for flat appearance)

                if chart_type != 'pie' or (is_multi_series and series_data):
                    # Bar/Column chart
                    chart_subtype = 'stacked' if chart_type == 'bar' else None
                    excel_chart = workbook.add_chart({'type': 'column', 'subtype': chart_subtype})

                    if is_multi_series and series_data:
                        # Multi-series column chart
                        for series_idx, series in enumerate(series_data):
                            series_name = series.get('name', f'Series {series_idx+1}')
                            color = get_series_color(series_name, series_idx, global_series_colors, color_scheme)

                            data_label_format = '0' if use_count_display else '0'
                            excel_chart.add_series({
                                'name': series_name,
                                'categories': ['Survey_Charts', data_start_row, start_col, data_start_row + len(chart_data) - 1, start_col],
                                'values': ['Survey_Charts', data_start_row, start_col + 1 + series_idx, data_start_row + len(chart_data) - 1, start_col + 1 + series_idx],
                                'fill': {'color': color},
                                'border': {'color': color, 'width': 1},
                                'data_labels': {
                                    'value': True,
                                    'font': {'name': font_family, 'size': 9, 'color': text_color},
                                    'num_format': data_label_format
                                }
                            })
                    else:
                        # Single-series column chart
                        # Configure data series for bar/column chart with color scheme
                        # Apply different colors to each data point
                        colors_for_chart = [get_color_by_scheme(i, color_scheme) for i in range(len(chart_data))]

                        # Use count or percentage column based on display type
                        value_col = start_col + 1 if use_count_display else start_col + 2
                        series_name = 'Count' if use_count_display else 'Percentage'
                        data_label_format = '0' if use_count_display else '0'

                        excel_chart.add_series({
                            'name': series_name,
                            'categories': ['Survey_Charts', data_start_row, start_col, data_start_row + len(chart_data) - 1, start_col],
                            'values': ['Survey_Charts', data_start_row, value_col, data_start_row + len(chart_data) - 1, value_col],
                            'data_labels': {
                                'value': True,
                                'font': {'name': font_family, 'size': 9, 'color': text_color},
                                'num_format': data_label_format
                            },
                            'points': [
                                {'fill': {'color': colors_for_chart[i]}, 'border': {'color': colors_for_chart[i], 'width': 2}}
                                for i in range(len(chart_data))
                            ]
                        })
                    
                    # Professional axis styling with dynamic scaling
                    # Calculate dynamic axis max (same as PowerPoint)
                    if chart_data:
                        if is_multi_series and series_data:
                            # For multi-series, find max across ALL series
                            all_percentages = []
                            for s in series_data:
                                for item in s.get('data', []):
                                    all_percentages.append(float(item.get('percentage', 0)))
                            percentages = all_percentages
                        else:
                            percentages = [float(item.get('percentage', 0)) for item in chart_data]
                        if percentages:
                            max_percentage = max(percentages)
                            # Add 20% padding and round up to nearest 10
                            padded_max = max_percentage * 1.2
                            axis_max = min(100, ((padded_max // 10) + 1) * 10)  # Cap at 100
                            # Minimum axis should be at least 20 for readability
                            axis_max = max(20, axis_max)
                        else:
                            axis_max = 100
                    else:
                        axis_max = 100
                    
                    # Set Y-axis based on display type
                    if use_count_display:
                        # For count display, calculate max from count values
                        if chart_data:
                            if is_multi_series and series_data:
                                counts = []
                                for s in series_data:
                                    for item in s.get('data', []):
                                        counts.append(int(float(item.get('count', 0))))
                            else:
                                counts = [int(float(item.get('count', 0))) for item in chart_data]
                            if counts:
                                max_count = max(counts)
                                # Add 20% padding and round up to nearest nice number
                                padded_max = max_count * 1.2
                                axis_max = int(((padded_max // 10) + 1) * 10)  # Round up to nearest 10
                            else:
                                axis_max = 100
                        else:
                            axis_max = 100

                        excel_chart.set_y_axis({
                            'name': 'Count (n)',
                            'name_font': {'name': font_family, 'size': 11, 'color': text_color},
                            'num_font': {'name': font_family, 'size': 9, 'color': text_color},
                            'major_gridlines': {'visible': True, 'line': {'color': '#E1E1E1', 'width': 0.5}},
                            'line': {'color': '#CCCCCC'},
                            'max': axis_max,
                            'min': 0
                        })
                    else:
                        excel_chart.set_y_axis({
                            'name': 'Percentage (%)',
                            'name_font': {'name': font_family, 'size': 11, 'color': text_color},
                            'num_font': {'name': font_family, 'size': 9, 'color': text_color},
                            'major_gridlines': {'visible': True, 'line': {'color': '#E1E1E1', 'width': 0.5}},
                            'line': {'color': '#CCCCCC'},
                            'max': axis_max,
                            'min': 0
                        })

                    excel_chart.set_x_axis({
                        'num_font': {'name': font_family, 'size': 9, 'color': text_color},
                        'line': {'color': '#CCCCCC'}
                    })
                    
                    # Set modern chart style
                    excel_chart.set_style(11)
                
                # Professional chart formatting
                excel_chart.set_title({
                    'name': title,
                    'name_font': {'name': font_family, 'size': 14, 'bold': True, 'color': text_color}
                })
                
                # Calculate dynamic chart dimensions
                title_lines = len(title) // 50 + 1  # Estimate title lines (50 chars per line)
                data_rows = len(chart_data)
                
                # Dynamic height based on data rows
                title_height = 45 + (title_lines - 1) * 30  # Extra height for wrapped titles
                legend_height = 60 if chart_type == 'pie' else 0  # Pie charts have legend
                per_row_height = 25  # Height per data row
                dynamic_height = title_height + legend_height + (data_rows * per_row_height) + 100  # +100 for axes/padding
                dynamic_height = min(900, max(250, dynamic_height))  # Cap between 250-900

                # Dynamic width based on data rows (more rows = wider for readability)
                dynamic_width = 500 + min(data_rows, 15) * 15  # Scale width slightly, cap contribution at 15 rows
                dynamic_width = min(750, max(450, dynamic_width))  # Cap between 450-750

                excel_chart.set_size({'width': dynamic_width, 'height': dynamic_height})
                
                # Remove borders for pie charts, keep subtle borders for column charts
                if chart_type == 'pie':
                    excel_chart.set_chartarea({
                        'border': {'none': True},
                        'fill': {'color': '#FFFFFF'}
                    })
                    
                    excel_chart.set_plotarea({
                        'border': {'none': True},
                        'fill': {'none': True}
                    })
                else:
                    excel_chart.set_chartarea({
                        'border': {'color': '#CCCCCC', 'width': 1},
                        'fill': {'color': '#FFFFFF'}
                    })
                    
                    excel_chart.set_plotarea({
                        'border': {'color': '#E1E1E1', 'width': 1},
                        'fill': {'color': '#FAFAFA'}
                    })
                
                # Show legend for multi-series or pie charts
                if is_multi_series or chart_type == 'pie':
                    excel_chart.set_legend({
                        'font': {'name': font_family, 'size': 10, 'color': text_color},
                        'position': 'bottom'
                    })
                else:
                    excel_chart.set_legend({'position': 'none'})
                
                # Position the chart next to the data table
                chart_col = start_col + data_width + 1
                chart_row = start_row + 1
                worksheet.insert_chart(chart_row, chart_col, excel_chart)
                
        except Exception as e:
            logger.error(f'Error creating chart {chart_index} with xlsxwriter: {str(e)}')
            import traceback
            traceback.print_exc()
            continue
    
    # Set professional column widths and row heights
    worksheet.set_column(0, 0, 30)  # Label column wider
    worksheet.set_column(1, 10, 15)  # Count, percentage, and multi-series columns
    worksheet.set_default_row(18)   # Slightly taller rows
    
    # Close workbook
    workbook.close()
    
    return temp_file.name