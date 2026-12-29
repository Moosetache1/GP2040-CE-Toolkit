// GP2040-CE Updater: back up a controller's settings, then update its firmware.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"runtime/debug"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

//go:embed ui.html
var page string

//go:embed oled.js
var oledJS string // the OLED drawing copy; pasted into the page where it says /*OLED*/

//go:embed icon/icon.svg
var iconSVG []byte

type Target struct {
	Tag      string   `json:"tag"`
	Date     string   `json:"date"`
	Beta     bool     `json:"beta"`
	Notes    string   `json:"notes"`
	Page     string   `json:"page"`
	Relation string   `json:"relation"` // newer, same, older, unknown
	Big      bool     `json:"big"`
	Board    string   `json:"board"` // matching build, empty when there is none
	Boards   []string `json:"boards"`
}
type VersionOption struct {
	Tag    string   `json:"tag"`
	Date   string   `json:"date"`
	Beta   bool     `json:"beta"`
	Older  bool     `json:"older"` // older than what's installed now
	Big    bool     `json:"big"`   // crosses a major/minor version boundary from what's installed
	Board  string   `json:"board"` // matching build for this board, empty when there is none
	Boards []string `json:"boards"`
}
type State struct {
	Phase       string          `json:"phase"` // idle preparing ready flashing done restoring
	Step        string          `json:"step"`
	Percent     int             `json:"percent"`
	Board       *Board          `json:"board"`
	Known       *Board          `json:"known"`
	Drive       string          `json:"drive"`
	Beta        bool            `json:"beta"`
	Target      *Target         `json:"target"`
	Versions    []VersionOption `json:"versions"`
	NetError    string          `json:"netError"`
	Error       string          `json:"error"`
	Warning     string          `json:"warning"`
	Notice      string          `json:"notice"`
	Backup      *Backup         `json:"backup"`
	Verified    string          `json:"verified"`
	Backups     []Saved         `json:"backups"`
	Eraser      obj             `json:"eraser"`     // the exact file Clean install uses, shown before anything is clicked
	Installing  string          `json:"installing"` // the build being installed
	Switched    bool            `json:"switched"`   // that build is for a different model than the controller reported
	Rescue      obj             `json:"rescue"`     // GP2040-CE's file that opens settings mode once
	Stalled     bool            `json:"stalled"`    // plugged in and on the network, but not answering
	Clean       bool            `json:"clean"`      // this install also wipes the board first
	Display     *DisplayData    `json:"display"`
	DisplayBusy bool            `json:"displayBusy"`
	Log         []string        `json:"log"`
}
type App struct {
	mu       sync.Mutex
	s        State
	subs     map[chan struct{}]bool
	lastSub  time.Time
	releases []Release
	fw       []byte
	fwInfo   uf2Info
	fwTag    string
	fwBoard  string
	old      Board
	root     string
	cancel   context.CancelFunc
	misses   int
	silent   int // polls in a row where the controller was on the network but did not answer
	hadBoard bool
	checking atomic.Bool
	inflight atomic.Int32 // configurator requests waiting on the controller
	lastOK   atomic.Int64 // when the controller last answered one
	sets     atomic.Int32 // settings groups written since a restore began
	badSets  atomic.Int32
	uiLogs   atomic.Int32
	restore  string            // folder of the backup being restored
	models   map[string]string // remembered board model choices, keyed by the controller's reported boardConfig
}

func (a *App) set(f func(*State)) {
	a.mu.Lock()
	f(&a.s)
	for c := range a.subs {
		select {
		case c <- struct{}{}:
		default:
		}
	}
	a.mu.Unlock()
}

const appName = "GP2040-CE Toolkit"

func (a *App) logPath() string { return filepath.Join(a.root, "updater-log.txt") }

// startLog keeps the log file from growing forever, marks where this run begins, and has Go
// write any crash into it, since a window app has nowhere else to show one. The log stays on
// this PC. The app never sends it anywhere.
func (a *App) startLog() {
	const most, keep = 1 << 20, 512 << 10
	if b, err := os.ReadFile(a.logPath()); err == nil && len(b) > most {
		b = b[len(b)-keep:]
		if i := bytes.IndexByte(b, '\n'); i >= 0 {
			b = b[i+1:]
		}
		os.WriteFile(a.logPath(), b, 0o644)
	}
	if h, err := os.OpenFile(a.logPath(), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644); err == nil {
		debug.SetCrashOutput(h, debug.CrashOptions{})
		h.Close() // SetCrashOutput keeps its own copy
	}
	a.log("---- %s started on %s ----", appName, runtime.GOOS)
}

// tidy keeps the Windows user name out of the log, so it is safe to share.
func tidy(s string) string {
	if h, err := os.UserHomeDir(); err == nil && len(h) > 3 {
		s = strings.ReplaceAll(s, h, "~")
	}
	return s
}

func (a *App) log(f string, v ...any) {
	line := time.Now().Format("15:04:05") + "  " + tidy(fmt.Sprintf(f, v...))
	a.set(func(s *State) {
		s.Log = append(s.Log, line)
		if len(s.Log) > 200 {
			s.Log = s.Log[len(s.Log)-200:]
		}
	})
	if h, err := os.OpenFile(a.logPath(), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644); err == nil {
		fmt.Fprintln(h, time.Now().Format("2006-01-02")+" "+line)
		h.Close()
	}
}

type flashDrive struct{ root, chip string }

func flashDrives() (out []flashDrive) {
	for _, r := range removableRoots() {
		b, err := os.ReadFile(filepath.Join(r, "INFO_UF2.TXT"))
		if err != nil {
			continue
		}
		t := strings.ToUpper(string(b))
		if strings.Contains(t, "RP2350") {
			out = append(out, flashDrive{r, "RP2350"})
		} else if strings.Contains(t, "RPI-RP2") {
			out = append(out, flashDrive{r, "RP2040"})
		}
	}
	return
}

// retarget works out which release fits the connected controller. Call with a.mu held.
func (a *App) retarget() {
	a.s.Target = nil
	r := pick(a.releases, a.s.Beta)
	if r == nil {
		return
	}
	v := parseVersion(r.Tag)
	t := &Target{Tag: r.Tag, Beta: r.isBeta(), Notes: r.Body, Page: r.Page, Boards: r.boards(), Relation: "unknown"}
	if p, err := time.Parse(time.RFC3339, r.Published); err == nil {
		t.Date = p.Format("Jan 2, 2006")
	}
	if b := a.s.Known; b != nil {
		if c := parseVersion(b.Version); c.ok {
			switch d := v.cmp(c); {
			case d > 0:
				t.Relation = "newer"
			case d == 0:
				t.Relation = "same"
			default:
				t.Relation = "older"
			}
			t.Big = v.n[0] != c.n[0] || v.n[1] != c.n[1]
		}
		if as := r.assetFor(b.Config); as != nil {
			t.Board = b.Config
		} else if chosen := a.models[b.Config]; chosen != "" && r.assetFor(chosen) != nil {
			// The exact name moved or split (e.g. a v0.8.0 model rename), but the person already
			// told us which one their controller is, so there is nothing to ask this time.
			t.Board = chosen
		}
	}
	a.s.Target = t
	a.s.Versions = a.otherVersions()
}

// otherVersions lists every release that could be installed, newest first, so the person can pick
// an older or newer one by hand instead of only ever getting whatever is newest. Call with a.mu held.
func (a *App) otherVersions() []VersionOption {
	var cur version
	if a.s.Known != nil {
		cur = parseVersion(a.s.Known.Version)
	}
	var out []VersionOption
	for i := range a.releases {
		r := &a.releases[i]
		v := parseVersion(r.Tag)
		if r.Draft || !v.ok || len(r.boards()) == 0 || (r.isBeta() && !a.s.Beta) {
			continue
		}
		o := VersionOption{Tag: r.Tag, Beta: r.isBeta(), Boards: r.boards()}
		if p, err := time.Parse(time.RFC3339, r.Published); err == nil {
			o.Date = p.Format("Jan 2, 2006")
		}
		if cur.ok {
			o.Older = v.cmp(cur) < 0
			o.Big = v.n[0] != cur.n[0] || v.n[1] != cur.n[1]
		}
		if a.s.Known != nil {
			if as := r.assetFor(a.s.Known.Config); as != nil {
				o.Board = a.s.Known.Config
			} else if chosen := a.models[a.s.Known.Config]; chosen != "" && r.assetFor(chosen) != nil {
				o.Board = chosen
			}
		}
		out = append(out, o)
	}
	sort.Slice(out, func(i, j int) bool { return parseVersion(out[i].Tag).cmp(parseVersion(out[j].Tag)) > 0 })
	if len(out) > 25 {
		out = out[:25]
	}
	return out
}

// releaseFor finds a specific release by tag, for the version picker. Call with a.mu held.
func (a *App) releaseFor(tag string) *Release {
	for i := range a.releases {
		if a.releases[i].Tag == tag {
			return &a.releases[i]
		}
	}
	return nil
}

func (a *App) checkReleases() {
	if !a.checking.CompareAndSwap(false, true) {
		return // one is already on its way
	}
	defer a.checking.Store(false)
	a.log("Checking GitHub for firmware")
	rs, err := fetchReleases(context.Background())
	if err != nil {
		a.log("Update check failed: %v", err)
		a.set(func(s *State) { s.NetError = err.Error() })
		return
	}
	a.set(func(s *State) { a.releases = rs; s.NetError = ""; s.Rescue = rescueInfo(rs); a.retarget() })
	if t := a.snapshot().Target; t != nil {
		a.log("Newest firmware on offer is %s", t.Tag)
	}
}
func (a *App) snapshot() State { a.mu.Lock(); defer a.mu.Unlock(); return a.s }

func (a *App) watch() {
	for {
		s := a.snapshot()
		// Page loads and button tests keep the controller busy, and prove it is there. Do not poll on top.
		busy := a.inflight.Load() > 0 || time.Since(time.UnixMilli(a.lastOK.Load())) < 3*time.Second
		if s.Phase != "preparing" && s.Phase != "flashing" && s.Phase != "restoring" && !(busy && s.Board != nil) {
			b := findBoard(context.Background())
			drive := ""
			if d := flashDrives(); len(d) > 0 {
				drive = d[0].root
			}
			a.sight(b, drive)
		}
		time.Sleep(1200 * time.Millisecond)
	}
}

func (a *App) sight(b *Board, drive string) {
	onNet := b == nil && drive == "" && boardOnNetwork()
	a.mu.Lock()
	if a.s.Phase == "preparing" || a.s.Phase == "flashing" || a.s.Phase == "restoring" {
		a.mu.Unlock()
		return
	}
	had := a.s.Board
	if b == nil {
		// Ride out a slow answer longer before concluding the controller is gone - a board
		// that's already in web configurator mode and just busy (another tab open on it, or
		// recovering from a Save/Reload/Auto-fit) can miss a few polls in a row without
		// actually having been unplugged.
		if a.misses++; a.misses < 5 && drive == "" {
			b = had
		}
	} else {
		a.misses, a.hadBoard = 0, true
	}
	// Unplugging takes the controller's network connection away with it. If that is still here
	// and nothing answers for a while, the controller is stuck (GP2040-CE issue 1809).
	if onNet && a.hadBoard {
		a.silent++
	} else {
		a.silent = 0
	}
	stalled := a.silent >= 8 && b == nil
	same := reflect.DeepEqual(had, b) && a.s.Drive == drive && a.s.Stalled == stalled
	newlyStalled := stalled && !a.s.Stalled
	phase := a.s.Phase
	a.mu.Unlock()
	if same {
		return
	}
	a.set(func(s *State) {
		s.Board, s.Drive, s.Stalled = b, drive, stalled
		if b != nil && s.Notice == rescueNotice {
			s.Notice = ""
		}
		if b != nil {
			if s.Known == nil || *s.Known != *b {
				if phase == "ready" {
					s.Phase, a.fw = "idle", nil
					s.Error = "A different controller is plugged in, so I cleared the prepared update."
				}
				s.Known = b
				s.Display = nil
				if phase != "done" {
					s.Backup = nil
				}
			}
			a.retarget()
		}
	})
	if b != nil && (had == nil || *had != *b) {
		a.log("Controller found: %s, firmware %s", b.Config, b.Version)
		if phase == "done" {
			a.verify(*b)
		}
	} else if b == nil && had != nil {
		a.log("Controller disconnected")
	}
	if newlyStalled {
		a.log("The controller is still plugged in but stopped answering")
	}
	if drive != "" && b == nil {
		a.log("A board is in flash mode at %s", drive)
	}
}

func (a *App) verify(b Board) {
	s := a.snapshot()
	msg := ""
	got, want := parseVersion(b.Version), parseVersion(a.fwTag)
	if !got.ok || got.n != want.n || got.pre != want.pre {
		msg = fmt.Sprintf("The controller reports %s, not %s. The update may not have taken.", b.Version, a.fwTag)
	} else if !strings.EqualFold(b.Config, a.fwBoard) {
		msg = fmt.Sprintf("The controller says it is %s, but I installed firmware for %s. The update may not have taken.", b.Config, a.fwBoard)
	} else {
		msg = "Confirmed: your controller is running " + b.Version + "."
		var now obj
		if s.Clean {
			msg += " It is a clean install, so it has the default settings."
		} else if s.Switched {
			msg += " It now has the right firmware for " + a.fwBoard + ", but settings from the other model may still be on it. If the buttons are wrong, update again and tick Clean install."
		} else if raw, err := boardGet(context.Background(), "/api/getPinMappings", 12*time.Second); err == nil && json.Unmarshal(raw, &now) == nil && s.Backup != nil {
			changed := 0
			for k, v := range s.Backup.pins {
				if n, ok := now[k]; ok && !reflect.DeepEqual(samePin(n), samePin(v)) {
					changed++
				}
			}
			if changed == 0 {
				msg += " Your button layout is the same as before."
			} else {
				msg += fmt.Sprintf(" %d button settings look different, so check them or restore your backup.", changed)
			}
		}
	}
	a.log("%s", msg)
	a.set(func(s *State) { s.Verified = msg })
}

// samePin reduces a pin entry to its action, since newer firmware adds extra fields.
func samePin(v any) any {
	if m, ok := v.(obj); ok {
		if x, ok := m["action"]; ok {
			return x
		}
	}
	return v
}

func (a *App) fail(err error) {
	if err == context.Canceled {
		a.log("Stopped")
		a.set(func(s *State) { s.Phase, s.Step = "idle", "" })
		return
	}
	a.log("Problem: %v", err)
	a.set(func(s *State) { s.Phase, s.Step, s.Error = "idle", "", "Something stopped the job: "+err.Error()+"." })
}

// backupOnly saves the settings without going on to an update.
func (a *App) backupOnly(ctx context.Context, b Board) {
	a.log("Backing up your settings")
	a.set(func(s *State) { s.Step = "Backing up your settings" })
	bk, err := backupBoard(ctx, a.root, b, func(p int) { a.set(func(s *State) { s.Percent = p }) })
	if err != nil {
		a.fail(err)
		return
	}
	a.log("Backup saved: %d groups of settings in %s", bk.Count, bk.Dir)
	a.refresh()
	a.set(func(s *State) { s.Phase, s.Step, s.Backup, s.Notice = "idle", "", bk, "Backup saved to "+bk.Dir })
}

// prepare backs the controller up, then downloads and checks the new firmware. It changes nothing.
func (a *App) prepare(ctx context.Context, b Board, r Release, as Asset, chosen string, extraWarn string) {
	say := func(t string) func(int) {
		a.log("%s", t)
		a.set(func(s *State) { s.Step, s.Percent = t, 0 })
		return func(p int) { a.set(func(s *State) { s.Percent = min(p, 100) }) }
	}
	bk, err := backupBoard(ctx, a.root, b, say("Backing up your settings"))
	if err != nil {
		a.fail(err)
		return
	}
	a.log("Backup saved: %d groups of settings in %s", bk.Count, bk.Dir)
	fw, err := download(ctx, as, say("Downloading "+r.Tag+" for "+chosen))
	if err != nil {
		a.fail(err)
		return
	}
	info, err := checkUF2(fw)
	if err != nil {
		a.fail(err)
		return
	}
	a.log("Firmware checked: %d blocks for %s", info.Blocks, info.Chip())
	warn := ""
	switch in := boardInside(fw, as.board(), r.boards()); in {
	case as.board():
		a.log("The board name inside the file is %s, which is right", in)
	case "":
		a.log("This firmware has no board name inside to check")
		warn = "This version is too old to carry a board name inside, so I could only go by the file's name."
	default:
		a.fail(fmt.Errorf("the firmware file is named for %s, but inside it says it is for %s. I didn't use it, and nothing was changed", chosen, in))
		return
	}
	for i := range a.releases { // keep the current firmware beside the backup, as a way back
		if o := a.releases[i]; strings.EqualFold(strings.TrimPrefix(o.Tag, "v"), strings.TrimPrefix(b.Version, "v")) {
			if oa := o.assetFor(b.Config); oa != nil {
				if ob, err := download(ctx, *oa, say("Saving a copy of your current firmware")); err == nil {
					if _, err := checkUF2(ob); err == nil && os.WriteFile(filepath.Join(bk.Dir, oa.Name), ob, 0o644) == nil {
						a.log("Saved your current firmware as a way back: %s", oa.Name)
					}
				}
			}
		}
	}
	a.refresh()
	if ctx.Err() != nil {
		a.fail(context.Canceled)
		return
	}
	if info.TouchesSettings {
		warn = strings.TrimSpace(warn + " This firmware file replaces the settings on the controller. You will need to restore your backup afterward.")
	}
	if extraWarn != "" {
		if warn != "" {
			warn = extraWarn + " " + warn
		} else {
			warn = extraWarn
		}
	}
	a.set(func(s *State) {
		a.fw, a.fwInfo, a.fwTag, a.fwBoard, a.old = fw, info, r.Tag, chosen, b
		s.Phase, s.Step, s.Backup, s.Warning, s.Clean, s.Installing, s.Switched = "ready", "", bk, warn, false, chosen, !sameModel(b.Config, chosen)
	})
}

func (a *App) flash(ctx context.Context) {
	say := func(t string) { a.log("%s", t); a.set(func(s *State) { s.Step, s.Percent = t, 0 }) }
	fail := func(err error) { // the backup and download stay ready, so flashing can be retried
		if err == context.Canceled {
			a.log("Stopped before anything was written")
			a.set(func(s *State) { s.Phase, s.Step = "ready", "" })
			return
		}
		a.log("Problem: %v", err)
		a.set(func(s *State) { s.Phase, s.Step, s.Error = "ready", "", err.Error() })
	}
	snap := a.snapshot()
	clean, wiped := snap.Clean, false
	var eraser []byte
	if clean { // everything is on this PC and checked before the controller is touched
		say("Downloading Raspberry Pi's flash eraser")
		var err error
		if eraser, err = download(ctx, nuke, nil); err != nil {
			fail(fmt.Errorf("I couldn't get Raspberry Pi's flash eraser: %v. Nothing was changed.", err))
			return
		}
		a.log("Flash eraser checked: %s", nuke.URL)
		// If the PC dies halfway, the board is blank but the file to fix it is beside the backup.
		p := filepath.Join(snap.Backup.Dir, "install-this-"+a.fwTag+"-"+a.fwBoard+".uf2")
		if err := os.WriteFile(p, a.fw, 0o644); err != nil {
			fail(fmt.Errorf("I couldn't save a copy of the firmware next to your backup, so I didn't erase anything."))
			return
		}
	}
	ds := flashDrives()
	if len(ds) > 1 {
		fail(fmt.Errorf("Two boards are in flash mode. Unplug the one you are not updating, then try again."))
		return
	}
	manual := "Unplug the controller, hold Select + Start + Up, and plug it back in"
	b := findBoard(ctx)
	if b != nil && len(ds) == 1 {
		fail(fmt.Errorf("Another board is already in flash mode. Unplug it, then try again."))
		return
	}
	if b != nil && *b != a.old {
		fail(fmt.Errorf("This is not the controller I backed up. Plug that one back in."))
		return
	}
	asked := time.Now()
	if b != nil {
		say("Restarting the controller into flash mode")
		if err := rebootToFlash(ctx); err != nil {
			a.log("No reply to the restart request, which is normal: %v", err)
		}
	} else if len(ds) == 0 {
		say(manual)
	}
	told := b == nil
	for len(ds) == 0 {
		select {
		case <-ctx.Done():
			fail(context.Canceled)
			return
		case <-time.After(500 * time.Millisecond):
		}
		if !told && time.Since(asked) > 20*time.Second {
			told = true
			say(manual)
		}
		if time.Since(asked) > 5*time.Minute {
			fail(fmt.Errorf("The controller never showed up in flash mode. Nothing was changed. Try again."))
			return
		}
		ds = flashDrives()
	}
	if len(ds) > 1 {
		fail(fmt.Errorf("Two boards are in flash mode. Unplug the one you are not updating, then try again."))
		return
	}
	d := ds[0]
	if d.chip != a.fwInfo.Chip() {
		fail(fmt.Errorf("This board has an %s chip but the firmware is for %s. Nothing was changed.", d.chip, a.fwInfo.Chip()))
		return
	}
	time.Sleep(700 * time.Millisecond) // let Windows finish mounting it
	if ctx.Err() != nil {
		fail(context.Canceled)
		return
	}
	left := func(root string, tries int) bool { // the drive disappears once the board has taken the file
		for i := 0; i < tries; i++ {
			if _, err := os.Stat(filepath.Join(root, "INFO_UF2.TXT")); err != nil {
				return true
			}
			time.Sleep(250 * time.Millisecond)
		}
		return false
	}
	if clean {
		say("Erasing the controller. Do not unplug")
		if err := a.write(d.root, eraser); err != nil {
			fail(fmt.Errorf("The eraser did not finish copying (%v). Unplug the controller, hold its BOOTSEL button while plugging it in, then try again.", err))
			return
		}
		if !left(d.root, 120) {
			fail(fmt.Errorf("The eraser was copied but did not start. Unplug the controller, hold its BOOTSEL button while plugging it in, then try again."))
			return
		}
		wiped = true
		// From here on Stop is ignored: the board is blank, and the only good way out is forward.
		blank := "The controller is blank and still needs its firmware. Plug it in and press the button again, or copy the file starting with install-this in your backup folder onto the RPI-RP2 or RP2350 drive."
		began, asked2 := time.Now(), false
		for ds = flashDrives(); len(ds) != 1; ds = flashDrives() {
			if !asked2 && time.Since(began) > 3*time.Minute {
				asked2 = true
				say("Unplug the controller and plug it straight back in")
			}
			if time.Since(began) > 10*time.Minute {
				fail(fmt.Errorf("The controller did not come back after it was erased. %s", blank))
				return
			}
			time.Sleep(500 * time.Millisecond)
		}
		if d = ds[0]; d.chip != a.fwInfo.Chip() {
			fail(fmt.Errorf("A different board showed up after the erase, so I stopped. %s", blank))
			return
		}
		a.log("The controller is erased and back in flash mode")
		time.Sleep(700 * time.Millisecond)
	}
	say("Writing the firmware. Do not unplug")
	if err := a.write(d.root, a.fw); err != nil {
		how := "hold Select + Start + Up or its BOOTSEL button while plugging it in"
		if wiped {
			how = "plug it back in"
		}
		fail(fmt.Errorf("The firmware did not finish writing (%v). Your controller is not broken: unplug it, %s, then press the button again.", err, how))
		return
	}
	gone := left(d.root, 120)
	if !gone {
		fail(fmt.Errorf("The firmware was copied but the controller did not restart. Unplug it, hold Select + Start + Up while plugging it in, then try again."))
		return
	}
	a.log("Firmware %s written. The controller restarted", a.fwTag)
	a.set(func(s *State) { s.Phase, s.Step, s.Board, s.Drive, s.Verified = "done", "", nil, "", "" })
}

// screenChanged keeps the Screen Layout tab in step when the status line or input history is changed
// in the configurator. The layout being edited is left alone.
func (a *App) screenChanged() {
	time.Sleep(400 * time.Millisecond)
	if s := a.snapshot(); s.Display == nil || s.Board == nil || s.Phase != "idle" || s.DisplayBusy {
		return
	}
	d, err := loadDisplay(context.Background())
	if err != nil {
		return
	}
	a.set(func(s *State) {
		if s.Display != nil {
			c := *s.Display
			c.Header, c.History = d.Header, d.History
			s.Display = &c
		}
	})
}

const rescueNotice = "The rescue file ran. Settings mode should open here by itself in a few seconds."

// rescue runs GP2040-CE's own force_webconfig file, for someone whose Start button no longer
// opens settings mode. The file is checked to load into memory only, never into the storage
// where the firmware and settings live.
func (a *App) rescue(ctx context.Context, d flashDrive, tag string, as Asset) {
	a.log("Downloading %s from GP2040-CE %s", as.Name, tag)
	b, err := download(ctx, as, func(p int) { a.set(func(s *State) { s.Percent = min(p, 100) }) })
	if err == nil {
		err = checkRescue(b, d.chip)
	}
	if err == nil && ctx.Err() != nil {
		err = context.Canceled
	}
	if err != nil {
		a.fail(err)
		return
	}
	a.set(func(s *State) { s.Step, s.Percent = "Starting the rescue file. Do not unplug", 0 })
	if err := a.write(d.root, b); err != nil {
		a.fail(fmt.Errorf("the rescue file did not finish copying (%v). Hold BOOTSEL while plugging the controller in, then try again", err))
		return
	}
	for i := 0; i < 80; i++ {
		if _, err := os.Stat(filepath.Join(d.root, "INFO_UF2.TXT")); err != nil {
			a.log("The rescue file ran and the controller restarted")
			a.set(func(s *State) { s.Phase, s.Step, s.Percent, s.Drive, s.Notice = "idle", "", 0, "", rescueNotice })
			return
		}
		time.Sleep(250 * time.Millisecond)
	}
	a.fail(fmt.Errorf("the rescue file was copied but the controller did not restart. Unplug it, hold BOOTSEL while plugging it in, then try again"))
}

func (a *App) write(root string, fw []byte) error {
	h, err := os.OpenFile(filepath.Join(root, "firmware.uf2"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return err
	}
	const chunk = 64 << 10
	for o := 0; o < len(fw); o += chunk {
		e := min(o+chunk, len(fw))
		if _, err := h.Write(fw[o:e]); err != nil {
			h.Close()
			return err
		}
		a.set(func(s *State) { s.Percent = e * 100 / len(fw) })
	}
	// The board restarts itself on the last block, so the final sync and close may fail: that is success.
	if err := h.Sync(); err != nil {
		a.log("Drive went away on the final step, which is normal")
	}
	h.Close()
	return nil
}

// clicked names the actions worth a line in the log, so it shows what led up to a problem.
var clicked = map[string]string{"prepare": "back up and update", "prepareversion": "back up and install another version", "backup": "back up", "flash": "install the firmware", "rescue": "open settings mode with the rescue file",
	"cancel": "stop", "restore": "restore a backup", "restoredisplay": "restore a screen layout", "deletebackup": "delete a backup",
	"displaypreset": "load a preset", "displaysave": "save the screen layout to the controller"}

func (a *App) act(name string, q obj) string {
	str := func(k string) string { v, _ := q[k].(string); return v }
	switch name {
	case "check":
		go a.checkReleases()
	case "beta":
		on, _ := q["on"].(bool)
		a.set(func(s *State) {
			if s.Phase == "idle" || s.Phase == "done" {
				s.Beta = on
				a.retarget()
			}
		})
	case "prepare":
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.s.Phase != "idle" || a.s.Board == nil || a.s.Target == nil {
			return "Plug the controller in first."
		}
		r := pick(a.releases, a.s.Beta)
		want := a.s.Target.Board
		ambiguous := want == ""
		if ambiguous {
			want = str("board")
		}
		// "Not your controller?": used once and never remembered, because the name the controller
		// reports now belongs to some other model.
		if o := str("other"); o != "" {
			want, ambiguous = o, false
		}
		as := r.assetFor(want)
		if as == nil {
			return "Choose your controller model first."
		}
		if ambiguous && want != "" {
			a.rememberModel(a.s.Board.Config, want)
		}
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		a.s.Phase, a.s.Error, a.s.Warning, a.s.Notice, a.s.Step, a.s.Percent = "preparing", "", "", "", "Starting", 0
		go a.prepare(ctx, *a.s.Board, *r, *as, want, "")
	case "prepareversion":
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.s.Phase != "idle" || a.s.Board == nil {
			return "Plug the controller in first."
		}
		r := a.releaseFor(str("tag"))
		if r == nil {
			return "That version is no longer listed. Check again."
		}
		want := ""
		ambiguous := false
		if as := r.assetFor(a.s.Board.Config); as != nil {
			want = a.s.Board.Config
		} else if chosen := a.models[a.s.Board.Config]; chosen != "" && r.assetFor(chosen) != nil {
			want = chosen
		} else {
			want, ambiguous = str("board"), true
		}
		as := r.assetFor(want)
		if as == nil {
			return "Choose your controller model first."
		}
		if ambiguous && want != "" {
			a.rememberModel(a.s.Board.Config, want)
		}
		extraWarn := ""
		if cur := parseVersion(a.s.Board.Version); cur.ok {
			if v := parseVersion(r.Tag); v.cmp(cur) < 0 {
				extraWarn = "This goes back to an older version, which can scramble some settings."
			} else if v.n[0] != cur.n[0] || v.n[1] != cur.n[1] {
				extraWarn = "This is a big version jump."
			}
		}
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		a.s.Phase, a.s.Error, a.s.Warning, a.s.Notice, a.s.Step, a.s.Percent = "preparing", "", "", "", "Starting", 0
		go a.prepare(ctx, *a.s.Board, *r, *as, want, extraWarn)
	case "backup":
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.s.Phase != "idle" || a.s.Board == nil {
			return "Plug the controller in first."
		}
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		a.s.Phase, a.s.Error, a.s.Notice, a.s.Step, a.s.Percent = "preparing", "", "", "Starting", 0
		go a.backupOnly(ctx, *a.s.Board)
	case "flash":
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.s.Phase != "ready" || a.fw == nil || a.s.Backup == nil {
			return "The backup has to finish first."
		}
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		clean, _ := q["clean"].(bool)
		a.s.Clean = clean
		a.s.Phase, a.s.Error, a.s.Step, a.s.Percent = "flashing", "", "Starting", 0
		go a.flash(ctx)
	case "rescue":
		ds := flashDrives()
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.s.Phase != "idle" {
			return "Finish what is running first."
		}
		if len(ds) == 0 {
			return "Hold the BOOTSEL button while plugging the controller in first."
		}
		if len(ds) > 1 {
			return "Two boards are in flash mode. Unplug the one you are not rescuing."
		}
		r, as := findRescue(a.releases)
		if as == nil {
			return "I couldn't find the rescue file. Check your internet connection and try again."
		}
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		a.s.Phase, a.s.Error, a.s.Notice, a.s.Step, a.s.Percent = "flashing", "", "", "Downloading the rescue file", 0
		go a.rescue(ctx, ds[0], r.Tag, *as)
	case "cancel":
		a.mu.Lock()
		if a.cancel != nil {
			a.cancel()
		}
		if a.s.Phase == "ready" {
			a.s.Phase, a.fw, a.s.Error, a.s.Clean = "idle", nil, "", false
		}
		a.mu.Unlock()
		a.set(func(*State) {})
	case "reset":
		a.set(func(s *State) {
			if s.Phase == "done" {
				s.Phase, s.Error, s.Verified, s.Clean, a.fw = "idle", "", "", false, nil
				a.retarget()
			}
		})
	case "folder":
		p := a.root
		if b := a.snapshot().Backup; b != nil {
			p = b.Dir
		}
		openFolder(p)
	case "showlog":
		showFile(a.logPath())
	case "deletebackup":
		// Deliberately not gated on the controller being connected or idle, unlike restore -
		// clearing out old backups is housekeeping on disk, nothing to do with the board.
		id := str("id")
		if id == "" || filepath.Base(id) != id || strings.ContainsAny(id, `/\:`) {
			return "Choose one first."
		}
		found := false
		for _, x := range a.snapshot().Backups {
			if x.ID == id {
				found = true
				break
			}
		}
		if !found {
			return "That backup is no longer there."
		}
		if err := os.RemoveAll(filepath.Join(a.root, id)); err != nil {
			return "Could not delete that backup: " + err.Error()
		}
		a.refresh()
	case "notice":
		a.set(func(s *State) { s.Notice, s.Error = "", "" })
	case "restore", "restoredisplay", "restorefail":
		return a.actSaved(name, str)
	case "displayload":
		a.mu.Lock()
		if a.s.Board == nil {
			a.mu.Unlock()
			return "Plug the controller in first."
		}
		if a.s.DisplayBusy {
			a.mu.Unlock()
			return ""
		}
		a.s.DisplayBusy = true
		a.mu.Unlock()
		go func() {
			d, err := loadDisplay(context.Background())
			a.set(func(s *State) {
				s.DisplayBusy = false
				if err != nil {
					s.Error = err.Error()
					return
				}
				s.Display = d
			})
			if err != nil {
				a.log("Problem reading the screen layout: %v", err)
			}
		}()
	case "displaypreset":
		a.mu.Lock()
		if a.s.Board == nil {
			a.mu.Unlock()
			return "Plug the controller in first."
		}
		if a.s.DisplayBusy {
			a.mu.Unlock()
			return ""
		}
		a.s.DisplayBusy = true
		a.mu.Unlock()
		idA, _ := q["presetA"].(float64)
		idB, _ := q["presetB"].(float64)
		go func() {
			d, err := loadPreset(context.Background(), int(idA), int(idB))
			a.set(func(s *State) {
				s.DisplayBusy = false
				if err != nil {
					s.Error = err.Error()
					return
				}
				s.Display = d
				s.Notice = "Loaded as a starting point. Drag, resize and add buttons, then save when you're happy."
			})
		}()
	case "displaysave":
		a.mu.Lock()
		if a.s.Board == nil {
			a.mu.Unlock()
			return "Plug the controller in first."
		}
		if a.s.DisplayBusy {
			a.mu.Unlock()
			return ""
		}
		a.s.DisplayBusy = true
		a.mu.Unlock()
		elemsA := elemsFromAny(q["elementsA"])
		elemsB := elemsFromAny(q["elementsB"])
		var history *bool
		if h, ok := q["history"].(bool); ok {
			history = &h
		}
		go func() {
			err := saveDisplayLayout(context.Background(), elemsA, elemsB, history)
			a.set(func(s *State) {
				s.DisplayBusy = false
				if err != nil {
					s.Error = err.Error()
					return
				}
				s.Notice = "Screen layout saved. Unplug the controller and plug it back in normally to see it."
				d := DisplayData{}
				if s.Display != nil {
					d = *s.Display // keep the status line, input history and pins
				}
				d.Supported, d.ElementsA, d.ElementsB = true, elemsA, elemsB
				if history != nil {
					d.History = *history
				}
				s.Display = &d
			})
		}()
	default:
		return "Unknown action."
	}
	return ""
}

// configurator passes everything outside /_app/ straight to the controller, so the pages shown
// are always the controller's own and always match its firmware.
func (a *App) configurator() http.HandlerFunc {
	to, _ := url.Parse(boardURL)
	p := &httputil.ReverseProxy{
		Rewrite: func(q *httputil.ProxyRequest) {
			q.SetURL(to)
			for _, h := range []string{"Cookie", "Origin", "Referer"} {
				q.Out.Header.Del(h)
			}
		},
		// The controller runs a very small web server, so send it only a few requests at a time.
		Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true, MaxConnsPerHost: 4, DisableCompression: true, DialContext: (&net.Dialer{Timeout: 5 * time.Second}).DialContext},
		ModifyResponse: func(r *http.Response) error {
			a.lastOK.Store(time.Now().UnixMilli())
			if p := r.Request.URL.Path; r.Request.Method == "POST" && r.StatusCode == 200 && (p == "/api/setDisplayOptions" || p == "/api/setGamepadOptions") {
				go a.screenChanged()
			}
			if r.Request.Method == "POST" && strings.HasPrefix(r.Request.URL.Path, "/api/set") {
				a.sets.Add(1)
				if r.StatusCode != 200 {
					a.badSets.Add(1)
				}
				if ph := a.snapshot().Phase; ph == "restoring" || r.StatusCode != 200 {
					go a.log("  Sent %s, the controller answered %d", r.Request.URL.Path, r.StatusCode)
				}
			}
			if !strings.HasPrefix(r.Request.URL.Path, "/assets/") { // never show last version's pages after an update
				r.Header.Set("Cache-Control", "no-store")
			}
			return nil
		},
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, err error) {
			if r.Method == "POST" {
				a.badSets.Add(1)
				go a.log("  Sent %s, no answer: %v", r.URL.Path, err)
			}
			http.Error(w, "The controller did not answer.", http.StatusBadGateway)
		},
	}
	return func(w http.ResponseWriter, r *http.Request) {
		if ph := a.snapshot().Phase; ph == "preparing" || ph == "flashing" {
			http.Error(w, "A backup or update is running.", http.StatusServiceUnavailable)
			return
		}
		a.inflight.Add(1)
		defer a.inflight.Add(-1)
		p.ServeHTTP(w, r)
	}
}

func main() {
	home, _ := os.UserHomeDir()
	docs := filepath.Join(home, "Documents")
	if _, err := os.Stat(docs); err != nil {
		docs = home
	}
	a := &App{subs: map[chan struct{}]bool{}, lastSub: time.Now(), root: filepath.Join(docs, "GP2040-CE Backups")}
	a.s.Phase = "idle"
	a.s.Eraser = obj{"name": nuke.Name, "url": nuke.URL, "page": nukePage, "sha256": strings.TrimPrefix(nuke.Digest, "sha256:")}
	os.MkdirAll(a.root, 0o755)
	a.models = loadModels(a.root)
	// A steady address lets the configurator remember its theme, language and button labels.
	ln, err := net.Listen("tcp", "127.0.0.1:47240")
	if err != nil {
		ln, err = net.Listen("tcp", "127.0.0.1:0")
	}
	if err != nil {
		fatal("The updater could not start: " + err.Error())
		return
	}
	host := ln.Addr().String()
	kb := make([]byte, 16)
	rand.Read(kb)
	key := hex.EncodeToString(kb)
	mux := http.NewServeMux()
	guard := func(h http.HandlerFunc) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			c, _ := r.Cookie("gp2040app")
			ok := c != nil && c.Value == key
			if r.URL.Path == "/_app/" && r.URL.Query().Get("k") == key {
				http.SetCookie(w, &http.Cookie{Name: "gp2040app", Value: key, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
				ok = true
			}
			if o := r.Header.Get("Origin"); r.Host != host || !ok || (o != "" && o != "http://"+host) {
				http.Error(w, "Open this from the GP2040-CE app.", 403)
				return
			}
			h(w, r)
		}
	}
	mux.HandleFunc("/", guard(a.configurator()))
	mux.HandleFunc("GET /_app/", guard(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Referrer-Policy", "no-referrer")
		fmt.Fprint(w, strings.Replace(page, "/*OLED*/", oledJS, 1))
	}))
	mux.HandleFunc("GET /_app/icon.svg", func(w http.ResponseWriter, r *http.Request) { // no key: browsers fetch icons without cookies
		w.Header().Set("Content-Type", "image/svg+xml")
		w.Write(iconSVG)
	})
	mux.HandleFunc("POST /_app/act", guard(func(w http.ResponseWriter, r *http.Request) {
		var q obj
		// 64KB: big enough for a full screen-layout save (up to 48 elements), which a plain
		// action body never approaches.
		json.NewDecoder(http.MaxBytesReader(w, r.Body, 65536)).Decode(&q)
		n, _ := q["do"].(string)
		if n == "uilog" { // a problem inside the window itself; short and few, it is only a hint
			if t, _ := q["text"].(string); t != "" && a.uiLogs.Add(1) <= 50 {
				a.log("Window problem: %s", strings.Join(strings.Fields(t[:min(len(t), 400)]), " "))
			}
			json.NewEncoder(w).Encode(obj{"error": ""})
			return
		}
		if what := clicked[n]; what != "" {
			if c, _ := q["clean"].(bool); c && n == "flash" {
				what += " (clean install)"
			}
			if id, _ := q["id"].(string); id != "" && len(id) < 120 {
				what += ": " + id
			}
			a.log("You chose: %s", what)
		}
		e := a.act(n, q)
		if e != "" {
			a.log("Not done: %s", e)
		}
		json.NewEncoder(w).Encode(obj{"error": e})
	}))
	mux.HandleFunc("GET /_app/backup-layout", guard(func(w http.ResponseWriter, r *http.Request) {
		id, known := r.URL.Query().Get("id"), false
		for _, x := range a.snapshot().Backups { // only ever a folder already on the list
			known = known || x.ID == id
		}
		w.Header().Set("Cache-Control", "no-store")
		if !known {
			json.NewEncoder(w).Encode(obj{"error": "That backup is no longer there."})
			return
		}
		d, err := backupLayout(filepath.Join(a.root, id))
		if err != nil {
			json.NewEncoder(w).Encode(obj{"error": err.Error()})
			return
		}
		json.NewEncoder(w).Encode(d)
	}))
	mux.HandleFunc("GET /_app/restore-file", guard(func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		dir, on := a.restore, a.s.Phase == "restoring"
		a.mu.Unlock()
		if !on {
			http.Error(w, "no restore running", 404)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		http.ServeFile(w, r, filepath.Join(dir, "settings.gp2040"))
	}))
	mux.HandleFunc("GET /_app/events", guard(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		c := make(chan struct{}, 1)
		c <- struct{}{}
		a.mu.Lock()
		a.subs[c] = true
		a.mu.Unlock()
		defer func() { a.mu.Lock(); delete(a.subs, c); a.lastSub = time.Now(); a.mu.Unlock() }()
		for {
			select {
			case <-r.Context().Done():
				return
			case <-time.After(15 * time.Second):
				fmt.Fprint(w, ": hi\n\n")
			case <-c:
				a.mu.Lock()
				b, _ := json.Marshal(a.s)
				a.mu.Unlock()
				fmt.Fprintf(w, "data: %s\n\n", b)
			}
			w.(http.Flusher).Flush()
		}
	}))
	go http.Serve(ln, mux)
	a.startLog()
	a.refresh()
	go a.checkReleases()
	go a.watch()
	if err := openWindow("http://" + host + "/_app/?k=" + key); err != nil {
		fatal("Could not open the updater window: " + err.Error())
		return
	}
	for { // close down a while after the window does, but never mid-job
		time.Sleep(2 * time.Second)
		a.mu.Lock()
		quit := len(a.subs) == 0 && time.Since(a.lastSub) > 12*time.Second && a.s.Phase != "flashing" && a.s.Phase != "preparing" && a.s.Phase != "restoring"
		a.mu.Unlock()
		if quit {
			return
		}
	}
}
