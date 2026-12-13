# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = "scaldys-project"
copyright = "2024-2026, Scaldys"
author = "Scaldys"

# Each guide is a Sphinx project of its own (docs/user_guide, docs/developer_guide).
html_title = "scaldys-project Developer Guide"

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = []

templates_path = ["_templates"]
exclude_patterns = []


# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "sphinx_rtd_theme"
# html_theme = "pydata_sphinx_theme"
html_static_path = ["_static"]
# Logo and favicon from scaldys-branding (copied into media/branding/ at the repository root)
html_logo = "../../../media/branding/scaldys-project_logo_dark.svg"
html_favicon = "../../../media/branding/scaldys-project_favicon.ico"
