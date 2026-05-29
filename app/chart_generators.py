"""
Chart generation functions - imports for different output formats
"""

from app.charts.excel_xlsxwriter import create_excel_with_charts_xlsxwriter
from app.charts.pdf_generator import create_pdf_with_charts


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




