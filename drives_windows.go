package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

var (
	k32          = syscall.NewLazyDLL("kernel32.dll")
	getDrives    = k32.NewProc("GetLogicalDrives")
	getDriveType = k32.NewProc("GetDriveTypeW")
	setErrorMode = k32.NewProc("SetErrorMode")
	messageBox   = syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
)

func init() { setErrorMode.Call(1) } // no "insert a disk" pop-ups for empty card readers

func removableRoots() (r []string) {
	mask, _, _ := getDrives.Call()
	for i := 2; i < 26; i++ { // skip A and B
		if mask&(1<<uint(i)) == 0 {
			continue
		}
		root := string(rune('A'+i)) + `:\`
		p, err := syscall.UTF16PtrFromString(root)
		if err != nil {
			continue
		}
		if t, _, _ := getDriveType.Call(uintptr(unsafe.Pointer(p))); t == 2 {
			r = append(r, root)
		}
	}
	return
}

func openWindow(u string) error {
	for _, base := range []string{os.Getenv("ProgramFiles(x86)"), os.Getenv("ProgramFiles"), os.Getenv("LocalAppData")} {
		if base == "" {
			continue
		}
		for _, exe := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`} {
			p := filepath.Join(base, exe)
			if _, err := os.Stat(p); err == nil {
				if exec.Command(p, "--app="+u, "--window-size=1240,900").Start() == nil {
					return nil
				}
			}
		}
	}
	return exec.Command("rundll32", "url.dll,FileProtocolHandler", u).Start()
}
func openFolder(p string) error { return exec.Command("explorer.exe", p).Start() }

// showFile opens the folder with the file already picked out. Explorer wants its own quoting here.
func showFile(p string) error {
	c := exec.Command("explorer.exe")
	c.SysProcAttr = &syscall.SysProcAttr{CmdLine: `explorer.exe /select,"` + p + `"`}
	return c.Start()
}
func fatal(s string) {
	t, _ := syscall.UTF16PtrFromString("GP2040-CE Updater")
	m, _ := syscall.UTF16PtrFromString(s)
	messageBox.Call(0, uintptr(unsafe.Pointer(m)), uintptr(unsafe.Pointer(t)), 0x10)
}
