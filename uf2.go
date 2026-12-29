package main

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"sort"
	"strings"
)

const (
	famRP2040   = 0xe48bff56
	famRP2350   = 0xe48bff59
	famAbsolute = 0xe48bff57
	cfgStart    = 0x101F8000 // the 32 KB where GP2040-CE keeps the user's settings
	cfgEnd      = 0x10200000
)

type uf2Info struct {
	Family          uint32
	Blocks          int
	TouchesSettings bool
}

func (u uf2Info) Chip() string {
	if u.Family == famRP2350 {
		return "RP2350"
	}
	return "RP2040"
}

// checkUF2 makes sure a file really is complete firmware for one of the chips we support.
func checkUF2(b []byte) (uf2Info, error) {
	var in uf2Info
	if len(b) == 0 || len(b)%512 != 0 {
		return in, errors.New("the firmware file is incomplete")
	}
	le := binary.LittleEndian
	seen := map[uint32]bool{}
	var want uint32
	for o := 0; o < len(b); o += 512 {
		k := b[o : o+512]
		if le.Uint32(k) != 0x0A324655 || le.Uint32(k[4:]) != 0x9E5D5157 || le.Uint32(k[508:]) != 0x0AB16F30 {
			return in, fmt.Errorf("the firmware file is damaged at block %d", o/512)
		}
		flags, addr, size := le.Uint32(k[8:]), le.Uint32(k[12:]), le.Uint32(k[16:])
		if flags&1 != 0 {
			continue
		}
		fam := le.Uint32(k[28:])
		if flags&0x2000 == 0 {
			return in, errors.New("the firmware file does not say which chip it is for")
		}
		if fam == famAbsolute {
			continue
		}
		if fam != famRP2040 && fam != famRP2350 {
			return in, fmt.Errorf("the firmware file is for a different chip (%#x)", fam)
		}
		if in.Family == 0 {
			in.Family, want = fam, le.Uint32(k[24:])
		} else if in.Family != fam {
			return in, errors.New("the firmware file mixes two chips")
		}
		seen[le.Uint32(k[20:])] = true
		if addr < cfgEnd && addr+size > cfgStart {
			in.TouchesSettings = true
		}
	}
	in.Blocks = len(seen)
	if in.Family == 0 || uint32(len(seen)) != want {
		return in, fmt.Errorf("the firmware file is missing pieces (%d of %d)", len(seen), want)
	}
	return in, nil
}

// checkRescue makes sure the rescue file is whole, is made for this chip, and only ever loads
// into the chip's memory. A file with even one block aimed at the storage that holds the firmware
// and settings is refused.
func checkRescue(b []byte, chip string) error {
	if len(b) == 0 || len(b)%512 != 0 {
		return errors.New("the rescue file is incomplete")
	}
	le := binary.LittleEndian
	mine := map[string]uint32{"RP2040": famRP2040, "RP2350": famRP2350}[chip]
	fits := false
	for o := 0; o < len(b); o += 512 {
		k := b[o : o+512]
		if le.Uint32(k) != 0x0A324655 || le.Uint32(k[4:]) != 0x9E5D5157 || le.Uint32(k[508:]) != 0x0AB16F30 {
			return errors.New("the rescue file is damaged")
		}
		if le.Uint32(k[8:])&0x2000 == 0 {
			return errors.New("the rescue file does not say which chip it is for")
		}
		addr, size := le.Uint32(k[12:]), le.Uint32(k[16:])
		if addr < 0x20000000 || size > 476 || addr+size > 0x20082000 {
			return errors.New("the rescue file would write over the controller's storage, so I didn't use it")
		}
		fits = fits || le.Uint32(k[28:]) == mine
	}
	if !fits {
		return errors.New("the rescue file is not made for this controller's chip")
	}
	return nil
}

// boardInside looks for the board name GP2040-CE builds into its own firmware, so a file that is
// for another controller is caught even when its file name is wrong. It returns want when that name
// is there, another board's name when only that is, and "" for firmware too old to carry one
// (checked against the official files: v0.7.5 and newer do, v0.7.0 does not).
func boardInside(uf2 []byte, want string, boards []string) string {
	le := binary.LittleEndian
	parts := map[uint32][]byte{}
	var at []uint32
	for o := 0; o+512 <= len(uf2); o += 512 {
		k := uf2[o : o+512]
		if le.Uint32(k[8:])&1 != 0 || le.Uint32(k[28:]) == famAbsolute {
			continue
		}
		addr, n := le.Uint32(k[12:]), min(le.Uint32(k[16:]), 476)
		if _, dup := parts[addr]; !dup {
			at = append(at, addr)
		}
		parts[addr] = k[32 : 32+n]
	}
	sort.Slice(at, func(i, j int) bool { return at[i] < at[j] })
	var all []byte
	for _, x := range at {
		all = append(all, parts[x]...)
	}
	has := func(name string) bool { // the whole word, ending the way C text does
		b := append([]byte(name), 0)
		for from := 0; ; {
			i := bytes.Index(all[from:], b)
			if i < 0 {
				return false
			}
			i += from
			if i == 0 || !isWord(all[i-1]) {
				return true
			}
			from = i + 1
		}
	}
	if has(want) {
		return want
	}
	for _, x := range boards {
		if !strings.EqualFold(x, want) && has(x) {
			return x
		}
	}
	return ""
}

func isWord(c byte) bool {
	return c >= '0' && c <= '9' || c >= 'A' && c <= 'Z' || c >= 'a' && c <= 'z'
}
