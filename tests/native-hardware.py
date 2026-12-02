"""ROM-free native hardware fixture; never touches the host's real sysfs."""
import pathlib, tempfile, subprocess, os
ROOT=pathlib.Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    root=pathlib.Path(d)
    for name,compat in (("plus",b"anbernic,rg-ds-plus\0rockchip,rk3568\0"),("unknown",b"other,board\0rockchip,rk3568\0")):
        p=root/name
        dt=p/"proc/device-tree";dt.mkdir(parents=True)
        (dt/"compatible").write_bytes(compat)
        (dt/"model").write_bytes(b"Anbernic RG DS Plus\0")
        policy=p/"sys/devices/system/cpu/cpufreq/policy0";policy.mkdir(parents=True)
        for k,v in {"scaling_governor":"schedutil","scaling_available_governors":"schedutil performance powersave",
                    "related_cpus":"0 1 2 3","scaling_min_freq":"408000","scaling_max_freq":"1416000",
                    "cpuinfo_max_freq":"1992000","scaling_cur_freq":"1104000"}.items():
            (policy/k).write_text(v+"\n")
    exe=root/"hardware"
    subprocess.run([os.environ.get("CC","gcc"),"-std=c99","-O2","-Wall","-Wextra","-Werror",
                    "-I"+str(ROOT/"port"),str(ROOT/"port/rgds/native_hardware.c"),
                    str(ROOT/"tests/native-hardware.c"),"-o",str(exe)],check=True)
    subprocess.run([str(exe),str(root/"plus"),str(root/"unknown")],check=True)
