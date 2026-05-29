"""
PDF chart generation using matplotlib and reportlab
"""

import tempfile
import logging
import os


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


def hex_to_rgb_normalized(hex_color):
    """Convert hex color to normalized RGB tuple (0-1 range) for matplotlib"""
    hex_color = hex_color.lstrip('#')
    r, g, b = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
    return (r/255, g/255, b/255)


def create_pdf_with_charts(charts_data: list, workspace_name: str):
    """Create PDF file with beautiful charts using matplotlib and reportlab"""
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.colors import HexColor
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import io
    import numpy as np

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
    text_color_rgb = hex_to_rgb_normalized(text_color_hex)

    # Get Express display type setting (percentage or count)
    express_display_type = charts_data.get('metadata', {}).get('settings', {}).get('express', {}).get('display_type', 'percentage')

    # Get global series colors if defined
    global_series_colors = charts_data.get('global_series_colors')

    # Try to register the selected font, fallback to Helvetica if not available
    try:
        # Map common font names to TTF files
        font_file_map = {
            'Segoe UI': ('segoeui.ttf', 'segoeuib.ttf'),
            'Arial': ('arial.ttf', 'arialbd.ttf'),
            'Georgia': ('georgia.ttf', 'georgiab.ttf'),
            'Times New Roman': ('times.ttf', 'timesbd.ttf'),
            'Verdana': ('verdana.ttf', 'verdanab.ttf'),
            'Poppins': ('Poppins-Regular.ttf', 'Poppins-Bold.ttf'),
            'Mulish': ('Mulish-Regular.ttf', 'Mulish-Bold.ttf'),
        }

        if font_family in font_file_map:
            regular_file, bold_file = font_file_map[font_family]
            pdfmetrics.registerFont(TTFont('CustomFont', regular_file))
            pdfmetrics.registerFont(TTFont('CustomFont-Bold', bold_file))
            base_font = 'CustomFont'
            bold_font = 'CustomFont-Bold'
        else:
            # For fonts not in the map, try direct registration
            pdfmetrics.registerFont(TTFont('CustomFont', f'{font_family.lower().replace(" ", "")}.ttf'))
            pdfmetrics.registerFont(TTFont('CustomFont-Bold', f'{font_family.lower().replace(" ", "")}b.ttf'))
            base_font = 'CustomFont'
            bold_font = 'CustomFont-Bold'
    except:
        # Fallback to Helvetica if custom font is not available
        base_font = 'Helvetica'
        bold_font = 'Helvetica-Bold'
        font_family = 'Helvetica'  # Update for matplotlib
    
    logger = logging.getLogger(__name__)
    
    # Create temporary PDF file
    temp_pdf = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
    temp_pdf.close()
    
    # Set up matplotlib style for professional charts
    plt.style.use('default')
    plt.rcParams.update({
        'font.family': 'sans-serif',
        'font.sans-serif': [font_family, 'Arial', 'DejaVu Sans'],
        'font.size': 11,
        'axes.titlesize': 16,
        'axes.labelsize': 12,
        'xtick.labelsize': 10,
        'ytick.labelsize': 10,
        'legend.fontsize': 11,
        'figure.titlesize': 18,
        'axes.spines.top': False,
        'axes.spines.right': False,
        'axes.spines.left': False,
        'axes.spines.bottom': False,
        'axes.grid': True,
        'grid.alpha': 0.2,
        'grid.linewidth': 0.8,
        'axes.axisbelow': True,
        'figure.facecolor': 'white',
        'axes.facecolor': '#fafafa',
        'text.color': text_color_rgb,
        'axes.labelcolor': text_color_rgb,
        'xtick.color': text_color_rgb,
        'ytick.color': text_color_rgb,
        'axes.edgecolor': text_color_rgb
    })
    
    # Create PDF document
    doc = SimpleDocTemplate(temp_pdf.name, pagesize=A4, 
                           rightMargin=40, leftMargin=40, 
                           topMargin=60, bottomMargin=40)
    
    story = []
    styles = getSampleStyleSheet()
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontName=bold_font,
        fontSize=24,
        spaceAfter=30,
        textColor=HexColor(text_color_hex),
        alignment=1  # Center alignment
    )
    
    chart_title_style = ParagraphStyle(
        'ChartTitle',
        parent=styles['Heading2'],
        fontName=bold_font,
        fontSize=16,
        spaceAfter=12,
        textColor=HexColor(text_color_hex),
        alignment=1
    )
    
    # Add main title
    story.append(Paragraph(f"Survey Analysis Report: {workspace_name}", title_style))
    story.append(Spacer(1, 20))
    
    # Keep track of temporary images for cleanup
    temp_images = []
    
    # Process each chart
    for chart_index, chart in enumerate(charts_data['charts']):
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
                continue

            title = chart.get('title', f'Chart {chart_index + 1}')

            # Get chart configuration with proper defaults
            chart_configurations = charts_data.get('chart_configurations', {})
            if not chart_configurations:  # Check if empty dict {}
                # If chart_configurations is empty, use defaults
                chart_type = 'column'
                color_scheme = 'default'
            else:
                chart_config = chart_configurations.get(chart.get('variable'), {})
                chart_type = chart_config.get('type', 'column')
                color_scheme = chart_config.get('colorScheme', 'default')

            # Extract data and handle type conversion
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
            
            # Create chart with enhanced styling
            fig, ax = plt.subplots(figsize=(12, 7))
            fig.patch.set_facecolor('white')
            
            if chart_type == 'pie':
                # Pie charts don't support multi-series well
                if is_multi_series and series_data:
                    chart_type = 'column'  # Convert to column for multi-series
                else:
                    # Beautiful pie chart with color scheme
                    colors_for_chart = [get_color_by_scheme(i, color_scheme) for i in range(len(labels))]
                    wedges, texts, autotexts = ax.pie(
                        percentages,
                        labels=labels,
                        colors=colors_for_chart,
                        autopct='%1.0f%%',
                        startangle=90,
                        textprops={'fontsize': 10, 'color': text_color_rgb},
                        wedgeprops={'edgecolor': 'white', 'linewidth': 2}
                    )

                    # Style the percentage labels
                    for autotext in autotexts:
                        autotext.set_color('white')
                        autotext.set_fontweight('bold')
                        autotext.set_fontsize(9)

                    ax.set_aspect('equal')

            if chart_type != 'pie' or (is_multi_series and series_data):
                if is_multi_series and series_data:
                    # Multi-series bar chart
                    x = np.arange(len(labels))
                    width = 0.8 / len(series_data)  # Dynamic width based on series count

                    for i, (series_values, series_name) in enumerate(zip(all_values, series_names)):
                        offset = (i - len(series_data)/2 + 0.5) * width
                        color = get_series_color(series_name, i, global_series_colors, color_scheme)
                        bars = ax.bar(x + offset, series_values, width,
                                     label=series_name, color=color, alpha=0.85,
                                     edgecolor='white', linewidth=1.5)

                        # Add value labels on bars
                        for bar in bars:
                            height = bar.get_height()
                            if height > 0:  # Only show label if value is non-zero
                                label_text = f'{int(height)}' if use_count_display else f'{int(height)}%'
                                ax.text(bar.get_x() + bar.get_width()/2., height,
                                       label_text, ha='center', va='bottom',
                                       fontsize=9, fontweight='bold', color=text_color_rgb)

                    ax.set_xticks(x)
                    ax.set_xticklabels(labels, rotation=45, ha='right')
                    ax.legend(loc='upper right', frameon=True, fancybox=True, shadow=True)
                else:
                    # Single-series bar/column chart
                    bar_colors = [get_color_by_scheme(i, color_scheme) for i in range(len(labels))]

                    # Use count or percentage based on display type
                    values_to_plot = counts if use_count_display else percentages

                    # Create bars with custom styling
                    bars = ax.bar(labels, values_to_plot,
                                 color=bar_colors,
                                 alpha=0.85,
                                 edgecolor='white',
                                 linewidth=2.5,
                                 capsize=0)

                    # Add gradient effect to bars
                    from matplotlib.colors import LinearSegmentedColormap

                    for i, (bar, color) in enumerate(zip(bars, bar_colors)):
                        # Apply rounded corners effect by adjusting bar properties
                        bar.set_capstyle('round')

                    # Add value labels on bars with better styling
                    for bar, value in zip(bars, values_to_plot):
                        height = bar.get_height()
                        label_text = f'{int(value)}' if use_count_display else f'{value:.0f}%'
                        ax.text(bar.get_x() + bar.get_width()/2., height + max(values_to_plot) * 0.01,
                               label_text,
                               ha='center', va='bottom',
                               fontweight='bold', fontsize=11,
                               color=text_color_rgb,
                               bbox=dict(boxstyle='round,pad=0.3',
                                       facecolor='white',
                                       edgecolor='#ddd',
                                       alpha=0.9))

                # Enhanced axis styling
                ylabel = 'Count (n)' if use_count_display else 'Percentage (%)'
                ax.set_ylabel(ylabel, fontsize=13, color=text_color_rgb, fontweight='medium')
                ax.set_xlabel('Responses', fontsize=13, color=text_color_rgb, fontweight='medium')
                ax.tick_params(colors=text_color_rgb, labelsize=10)
                
                # Rotate x-axis labels if needed with better styling
                if labels and len(max(labels, key=lambda x: len(str(x)))) > 15:
                    plt.xticks(rotation=45, ha='right')
                
                # Set dynamic axis scaling based on data
                if use_count_display:
                    # For count display, scale based on count values
                    if counts:
                        max_count = max(counts)
                        # Add 20% padding and round up to nearest nice number
                        padded_max = max_count * 1.2
                        axis_max = int(((padded_max // 10) + 1) * 10)  # Round up to nearest 10
                        ax.set_ylim(0, axis_max)
                else:
                    # For percentage display, capped at 100
                    if percentages:
                        max_percentage = max(percentages)
                        # Add 20% padding and round up to nearest 10
                        padded_max = max_percentage * 1.2
                        axis_max = min(100, ((padded_max // 10) + 1) * 10)  # Cap at 100
                        # Minimum axis should be at least 20 for readability
                        axis_max = max(20, axis_max)
                        ax.set_ylim(0, axis_max)
                
                # Enhanced grid styling
                ax.grid(True, alpha=0.3, linestyle='-', linewidth=0.8, color='#bdc3c7')
                ax.set_axisbelow(True)
                
                # Add subtle background styling
                ax.set_facecolor('#fdfdfd')
                
                # Remove spines for cleaner look
                for spine in ax.spines.values():
                    spine.set_visible(False)
                
                # Add a subtle border around the plot area
                ax.add_patch(plt.Rectangle((ax.get_xlim()[0], ax.get_ylim()[0]), 
                                         ax.get_xlim()[1] - ax.get_xlim()[0], 
                                         ax.get_ylim()[1] - ax.get_ylim()[0], 
                                         fill=False, edgecolor='#ecf0f1', linewidth=2))
            
            # Remove chart title since it's already shown in PDF above the chart
            # Adjust layout with better spacing
            plt.tight_layout()
            
            # Save chart to temporary image
            temp_img = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
            temp_img.close()  # Close file handle before saving
            temp_images.append(temp_img.name)  # Track for cleanup
            
            plt.savefig(temp_img.name, dpi=300, bbox_inches='tight', 
                       facecolor='white', edgecolor='none')
            plt.close(fig)
            
            # Verify image was created successfully
            if not os.path.exists(temp_img.name) or os.path.getsize(temp_img.name) == 0:
                logger.error(f'Failed to create chart image for chart {chart_index}')
                continue
            
            # Add chart title to PDF
            story.append(Paragraph(title, chart_title_style))
            story.append(Spacer(1, 12))
            
            # Add chart image to PDF with larger size for better quality
            try:
                story.append(Image(temp_img.name, width=7.5*inch, height=4.8*inch))
                story.append(Spacer(1, 20))
            except Exception as img_error:
                logger.error(f'Failed to add image to PDF for chart {chart_index}: {img_error}')
                # Continue without the image
                story.append(Paragraph(f"[Chart {chart_index + 1}: Image could not be generated]", styles['Normal']))
                story.append(Spacer(1, 20))
            
            # Add data table
            from reportlab.platypus import Table, TableStyle

            if is_multi_series and series_data:
                # Multi-series table
                table_data = [['Response'] + series_names]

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
                            label_data[label].append(f"{float(percentage):.1f}%")

                for label, percentages_list in label_data.items():
                    table_data.append([label] + percentages_list)

                # No total row for multi-series
            else:
                # Single-series table
                # Detect if this is a multiple select question
                total_percentage = sum(float(item.get('percentage', 0)) for item in chart_data)
                is_multiple_select = (abs(total_percentage - 100) > 5) or 'brand_awareness' in title.lower() or 'select all' in title.lower() or 'multiple' in title.lower()

                # Create table data with proper type conversion
                table_data = [['Response', 'Count', 'Percentage']]
                for item in chart_data:
                    label = str(item.get('label', ''))
                    count = item.get('count', 0)
                    percentage = item.get('percentage', 0)

                    table_data.append([
                        label,
                        str(int(float(count))) if isinstance(count, (int, float, str)) and str(count).replace('.', '').isdigit() else str(count),
                        f"{float(percentage):.0f}%" if isinstance(percentage, (int, float)) else str(percentage)
                    ])

                # Add total row
                if chart_data:
                    total_count = sum(int(float(item.get('count', 0))) for item in chart_data if str(item.get('count', 0)).replace('.', '').isdigit())

                    # For multiple select questions, leave percentage blank
                    total_percentage_text = "-" if is_multiple_select else f"{total_percentage:.0f}%"

                    table_data.append([
                        'Total',
                        str(total_count),
                        total_percentage_text
                    ])
            
            # Create and style table with dynamic column widths
            if is_multi_series and series_data:
                # Multi-series: first column wider, rest equal
                num_series = len(series_data)
                col_widths = [3*inch] + [1.5*inch] * num_series
                table = Table(table_data, colWidths=col_widths)
                last_row_index = len(table_data) - 1

                table.setStyle(TableStyle([
                    # Header row styling
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1F4788')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), bold_font),
                    ('FONTSIZE', (0, 0), (-1, 0), 11),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),

                    # Data rows styling
                    ('BACKGROUND', (0, 1), (-1, last_row_index), HexColor('#F8F9FA')),
                    ('TEXTCOLOR', (0, 1), (-1, last_row_index), HexColor('#333333')),
                    ('FONTNAME', (0, 1), (-1, last_row_index), base_font),
                    ('FONTSIZE', (0, 1), (-1, last_row_index), 9),
                    ('ALIGN', (1, 1), (-1, last_row_index), 'CENTER'),

                    # Grid
                    ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#CCCCCC')),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, -1), 8),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                ]))
            else:
                # Single-series table
                table = Table(table_data, colWidths=[3*inch, 1*inch, 1*inch])
                # Calculate last row index for total row styling
                last_row_index = len(table_data) - 1

                table.setStyle(TableStyle([
                    # Header row styling
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1F4788')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), bold_font),
                    ('FONTSIZE', (0, 0), (-1, 0), 11),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),

                    # Data rows styling (excluding total row)
                    ('BACKGROUND', (0, 1), (-1, last_row_index-1), HexColor('#F8F9FA')),
                    ('TEXTCOLOR', (0, 1), (-1, last_row_index-1), HexColor('#333333')),
                    ('FONTNAME', (0, 1), (-1, last_row_index-1), base_font),
                    ('FONTSIZE', (0, 1), (-1, last_row_index-1), 9),
                    ('ALIGN', (1, 1), (-1, last_row_index-1), 'CENTER'),

                    # Total row styling
                    ('BACKGROUND', (0, last_row_index), (-1, last_row_index), HexColor('#E6E6E6')),
                ('TEXTCOLOR', (0, last_row_index), (-1, last_row_index), HexColor('#1F4788')),
                ('FONTNAME', (0, last_row_index), (-1, last_row_index), bold_font),
                ('FONTSIZE', (0, last_row_index), (-1, last_row_index), 10),
                ('ALIGN', (1, last_row_index), (-1, last_row_index), 'CENTER'),
                
                # General styling
                ('GRID', (0, 0), (-1, -1), 1, HexColor('#E1E1E1')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('ROWBACKGROUNDS', (0, 1), (-1, last_row_index-1), [colors.white, HexColor('#F8F9FA')])
            ]))
            
            story.append(table)
            story.append(Spacer(1, 30))
            
            # Add page break if not the last chart
            if chart_index < len(charts_data['charts']) - 1:
                story.append(PageBreak())
                
        except Exception as e:
            logger.error(f'Error creating PDF chart {chart_index}: {str(e)}')
            import traceback
            traceback.print_exc()
            continue
    
    # Build PDF
    try:
        doc.build(story)
    except Exception as pdf_error:
        logger.error(f'Error building PDF: {pdf_error}')
        # Clean up temp images before re-raising
        for img_path in temp_images:
            try:
                if os.path.exists(img_path):
                    os.unlink(img_path)
            except:
                pass
        raise
    
    # Clean up temporary images after PDF is built
    for img_path in temp_images:
        try:
            if os.path.exists(img_path):
                os.unlink(img_path)
        except Exception as cleanup_error:
            logger.warning(f'Could not clean up temp image {img_path}: {cleanup_error}')
    
    return temp_pdf.name