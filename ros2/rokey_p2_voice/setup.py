from setuptools import find_packages, setup

package_name = "rokey_p2_voice"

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
    description="Wake word, STT, and intent extraction node skeleton.",
    license="TODO",
    entry_points={
        "console_scripts": [
            "stt_node = rokey_p2_voice.stt_node:main",
            "voice_node = rokey_p2_voice.voice_node:main",
        ],
    },
)
