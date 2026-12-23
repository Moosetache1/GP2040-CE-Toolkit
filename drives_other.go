//go:build !windows

package main

import (
	"os"
	"path/filepath"
)

func init() {
	if v := os.Getenv("TEST_BOARD"); v != "" {
		boardURL = v
	}
	if v := os.Getenv("TEST_RELEASES"); v != "" {
		releasesURL = v
	}
}
func removableRoots() (r []string) {
	m, _ := filepath.Glob(filepath.Join(os.Getenv("TEST_DRIVES"), "*"))
	return m
}
func openWindow(u string) error { println("URL " + u); return nil }
func openFolder(p string) error { println("FOLDER " + p); return nil }
func fatal(s string)            { println(s) }
