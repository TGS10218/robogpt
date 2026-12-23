from setuptools import find_packages, setup

package_name = "rokey_p2_bringup"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", ["launch/bringup.launch.py"]),
        (f"share/{package_name}/config", ["config/default.yaml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="ROKEY B2",
    maintainer_email="l.jaebeom@gmail.com",
    description="Launch files and shared parameters for the ROKEY P2 nodes.",
    license="TODO",
)
