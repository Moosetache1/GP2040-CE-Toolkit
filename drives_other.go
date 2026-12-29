//go:build !windows

package main

import (
	"os"
	"path/filepath"
	"strings"
)

func init() {
	if v := os.Getenv("TEST_BOARD"); v != "" {
		boardURL = v
	}
	boardOnNetwork = func() bool { _, err := os.Stat(filepath.Join(os.Getenv("TEST_DRIVES"), "net")); return err == nil }
	if v := os.Getenv("TEST_RELEASES"); v != "" {
		releasesURL = v
		if d := os.Getenv("TEST_NUKE"); d != "" { // size and checksum of the stand-in eraser
			nuke = Asset{Name: "nuke", URL: strings.TrimSuffix(v, "/rel") + "/dl/nuke", Digest: d}
		}
	}
}
func removableRoots() (r []string) {
	m, _ := filepath.Glob(filepath.Join(os.Getenv("TEST_DRIVES"), "*"))
	return m
}
func openWindow(u string) error { println("URL " + u); return nil }
func openFolder(p string) error { println("FOLDER " + p); return nil }
func showFile(p string) error   { return openFolder(filepath.Dir(p)) }
func fatal(s string)            { println(s) }
