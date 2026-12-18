"""
Setup script for My Custom App (Frappe v14)
Chapter 3: Anatomy of an App

Apps created with `bench new-app` on v15 have no setup.py: the package is
described by pyproject.toml (next to this file) instead. Keep a setup.py
only while you still need to support v14 benches.
"""

from setuptools import find_packages, setup

from my_custom_app import __version__ as version

setup(
    name="my_custom_app",
    version=version,
    description="Example application demonstrating Frappe app structure",
    author="Mastering ERPNext Development",
    author_email="contact@example.com",
    packages=find_packages(),
    zip_safe=False,
    include_package_data=True,
    # frappe itself is installed and managed by bench; list only extra PyPI packages
    install_requires=[],
)
