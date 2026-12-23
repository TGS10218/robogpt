from setuptools import find_packages, setup

package_name = "rokey_p2_task"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="ROKEY B2",
    maintainer_email="l.jaebeom@gmail.com",
    description="Pick-and-place worker: posx × hand-eye YAML plus MoveLine.",
    license="TODO",
    entry_points={
        "console_scripts": [
            "pick_and_place_worker = rokey_p2_task.worker:main",
            "scan_workspace_worker = rokey_p2_task.scan_worker:main",
        ],
    },
)
