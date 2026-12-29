package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

// DispElem is one drawn element on the OLED button-layout screen: a button, a direction
// pad button, a GPIO-pin button, a hall-effect button, a lever, or a decorative shape.
// The field names and ranges mirror GP2040-CE's own GPButtonParameters exactly, so an
// element read from the controller can be packed straight back the same way.
type DispElem struct {
	ID         string `json:"id"`
	Side       string `json:"side"` // "A" (left half) or "B" (right half)
	Type       int    `json:"type"`
	X1         int    `json:"x1"`
	Y1         int    `json:"y1"`
	X2         int    `json:"x2"`
	Y2         int    `json:"y2"`
	Stroke     int    `json:"stroke"`
	Fill       int    `json:"fill"`
	Value      int    `json:"value"`
	Shape      int    `json:"shape"`
	AngleStart int    `json:"angleStart"`
	AngleEnd   int    `json:"angleEnd"`
	Closed     int    `json:"closed"`
}

// GPElement values (proto/enums.proto GPElement). Only BtnButton, DirButton, PinButton
// and HEButton take a freely assignable input; Lever and Shape are decorative.
const (
	gpElementBtnButton = 2
	gpElementDirButton = 3
	gpElementPinButton = 4
	gpElementLever     = 5
	gpElementShape     = 8
	gpElementHEButton  = 9
)

// GPShape_Type values (proto/enums.proto GPShape_Type).
const (
	gpShapeEllipse = 0
	gpShapeSquare  = 1
	gpShapePill    = 5
)

const customLayoutElementBytes = 12
const customLayoutMaxBytes = 288 // nanopb max_size on customLayoutA/B
const customLayoutMaxElements = customLayoutMaxBytes / customLayoutElementBytes

// BUTTON_LAYOUT_CUSTOM_DEFINED_A / _B (proto/enums.proto ButtonLayout / ButtonLayoutRight).
// Saving always switches both sides into this mode: it is the only mode the firmware
// draws from the saved element bytes rather than a name baked into the firmware itself.
const buttonLayoutCustomDefinedA = 42
const buttonLayoutCustomDefinedB = 48

// Preset names for the "start from a preset" picker are no longer guessed here. An earlier
// version hardcoded GP2040-CE's built-in named screen layouts (proto/enums.proto ButtonLayout
// / ButtonLayoutRight) in dropdown order, sourced from one spoken reading of a live board's
// dropdowns plus the official docs for spelling - but that's exactly the kind of thing that
// drifts between firmware versions and is easy to get subtly wrong past the first few entries,
// which is what happened. The UI now reads the real names and IDs straight out of the
// embedded configurator's own Display Configuration page (same technique as the restore
// automation), so there's nothing to hardcode or keep in sync here anymore.

type rawElement struct {
	ElementType int `json:"elementType"`
	Parameters  struct {
		X1, Y1, X2, Y2               int
		Stroke, Fill, Value, Shape   int
		AngleStart, AngleEnd, Closed int
	} `json:"parameters"`
}

type layoutsResp struct {
	DisplayLayouts struct {
		ButtonLayoutID      int                   `json:"buttonLayoutId"`
		ButtonLayout        map[string]rawElement `json:"buttonLayout"`
		ButtonLayoutRightID int                   `json:"buttonLayoutRightId"`
		ButtonLayoutRight   map[string]rawElement `json:"buttonLayoutRight"`
	} `json:"displayLayouts"`
}

func sortedElems(m map[string]rawElement, side string) []DispElem {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool {
		a, _ := strconv.Atoi(keys[i])
		b, _ := strconv.Atoi(keys[j])
		return a < b
	})
	out := make([]DispElem, 0, len(keys))
	for i, k := range keys {
		r := m[k]
		p := r.Parameters
		out = append(out, DispElem{
			ID: side + strconv.Itoa(i), Side: side, Type: r.ElementType,
			X1: p.X1, Y1: p.Y1, X2: p.X2, Y2: p.Y2,
			Stroke: p.Stroke, Fill: p.Fill, Value: p.Value, Shape: p.Shape,
			AngleStart: p.AngleStart, AngleEnd: p.AngleEnd, Closed: p.Closed,
		})
	}
	return withoutStandIn(out)
}

// DisplayData is what the UI needs to show and edit the OLED's button picture.
type DisplayData struct {
	Supported bool       `json:"supported"` // false on firmware older than v0.8.0 (no customLayoutA/B)
	ElementsA []DispElem `json:"elementsA"`
	ElementsB []DispElem `json:"elementsB"`
	Header    string     `json:"header"`  // status line the firmware prints over the top row
	History   bool       `json:"history"` // input history on: the firmware squeezes the picture to make room
	Pins      []PinInfo  `json:"pins"`    // assigned GPIO pins, for "show this exact pin" elements
}

// PinInfo is one GPIO pin that already does something in the pin mapping, so the editor
// can offer it by name instead of a bare number.
type PinInfo struct {
	Pin    int    `json:"pin"`
	Action string `json:"action"`
}

// gpioActionNames covers the GpioAction values (proto/enums.proto) worth showing a short
// name for; anything else just shows as a plain pin number.
var gpioActionNames = map[int]string{
	1: "Up", 2: "Down", 3: "Left", 4: "Right",
	5: "B1", 6: "B2", 7: "B3", 8: "B4", 9: "L1", 10: "R1", 11: "L2", 12: "R2",
	13: "S1", 14: "S2", 15: "A1", 16: "A2", 17: "L3", 18: "R3", 19: "Fn",
	41: "A3", 42: "A4",
}

// assignedPins returns the GPIO pins that already do something (a button, direction, or
// similar) according to the pin mapping, named where a name is known. Shared by the
// screen-layout and LED-color editors, which both let you target a pin by name.
func assignedPins(ctx context.Context) []PinInfo {
	var pins []PinInfo
	pm, err := getObj(ctx, "/api/getPinMappings")
	if err != nil {
		return pins
	}
	for i := 0; i < 30; i++ {
		v, ok := pm[fmt.Sprintf("pin%02d", i)]
		if !ok {
			continue
		}
		m, _ := v.(obj)
		act, _ := m["action"].(float64)
		if act == 0 || act == -5 || act == -10 { // addon-owned, reserved, or unset
			continue
		}
		name := gpioActionNames[int(act)]
		if name == "" {
			name = "assigned"
		}
		pins = append(pins, PinInfo{Pin: i, Action: name})
	}
	return pins
}

// loadDisplay reads the controller's current, already-computed OLED picture (whichever
// layout is active, named or custom) so the editor always starts from what the screen
// really shows right now, plus the list of GPIO pins already doing something, so a
// "show this physical pin" element can be labelled instead of just numbered.
func loadDisplay(ctx context.Context) (*DisplayData, error) {
	b, err := boardGet(ctx, "/api/getButtonLayouts", 10*time.Second)
	if err != nil {
		return nil, errors.New("could not read the current screen layout from the controller")
	}
	var lr layoutsResp
	if json.Unmarshal(b, &lr) != nil {
		return nil, errors.New("could not read the current screen layout from the controller")
	}
	opts, err := getObj(ctx, "/api/getDisplayOptions")
	if err != nil {
		return nil, err
	}
	_, supported := opts["customLayoutA"]
	pins := assignedPins(ctx)
	gp, _ := getObj(ctx, "/api/getGamepadOptions") // only for the preview's status line; fine without
	return &DisplayData{
		Supported: supported,
		Header:    statusLine(opts, gp),
		History:   truthy(opts["inputHistoryEnabled"]),
		ElementsA: sortedElems(lr.DisplayLayouts.ButtonLayout, "A"),
		ElementsB: sortedElems(lr.DisplayLayouts.ButtonLayoutRight, "B"),
		Pins:      pins,
	}, nil
}

func packElement(e DispElem) [customLayoutElementBytes]byte {
	var b [customLayoutElementBytes]byte
	b[0] = byte(e.Type)
	b[1] = byte(clampByte(e.X1))
	b[2] = byte(clampByte(e.Y1))
	b[3] = byte(clampByte(e.X2))
	b[4] = byte(clampByte(e.Y2))
	b[5] = byte(e.Stroke&0x01) | byte((e.Fill&0x03)<<1) | byte((e.Shape&0x07)<<3) | byte((e.Closed&0x01)<<6)
	b[6] = byte(e.Value & 0xFF)
	b[7] = byte((e.Value >> 8) & 0xFF)
	b[8] = byte(e.AngleStart & 0xFF)
	b[9] = byte((e.AngleStart >> 8) & 0xFF)
	b[10] = byte(e.AngleEnd & 0xFF)
	b[11] = byte((e.AngleEnd >> 8) & 0xFF)
	return b
}

// emptySide stands in for a side with no buttons. It is an ordinary shape that the firmware and the
// configurator both accept, but at 200,100 it never reaches the 128 by 64 screen.
var emptySide = DispElem{Type: gpElementShape, X1: 200, Y1: 100}

func withoutStandIn(es []DispElem) []DispElem {
	if len(es) == 1 && packElement(es[0]) == packElement(emptySide) {
		return nil
	}
	return es
}

func clampByte(v int) int {
	if v < 0 {
		return 0
	}
	if v > 255 {
		return 255
	}
	return v
}

// encodeLayout packs elements into the same base64 the real firmware decodes in
// LayoutManager::drawCustomDefined, dropping anything past the 288-byte limit.
func encodeLayout(elems []DispElem) string {
	buf := make([]byte, 0, len(elems)*customLayoutElementBytes)
	for _, e := range elems {
		if len(buf)+customLayoutElementBytes > customLayoutMaxBytes {
			break
		}
		p := packElement(e)
		buf = append(buf, p[:]...)
	}
	// A side with nothing at all makes the firmware bring its default buttons back at the next
	// start (config_utils.cpp), so an empty side is saved as one dot far outside the screen.
	if len(buf) == 0 {
		p := packElement(emptySide)
		buf = append(buf, p[:]...)
	}
	return base64.StdEncoding.EncodeToString(buf)
}

// elemsFromAny converts the JS-side element array (sent back as part of the "displaysave"
// action) into DispElem. Unknown/missing numeric fields default to 0.
func elemsFromAny(v any) []DispElem {
	list, _ := v.([]any)
	out := make([]DispElem, 0, len(list))
	num := func(m map[string]any, k string) int {
		f, _ := m[k].(float64)
		return int(f)
	}
	for _, it := range list {
		m, ok := it.(map[string]any)
		if !ok {
			continue
		}
		side, _ := m["side"].(string)
		id, _ := m["id"].(string)
		out = append(out, DispElem{
			ID: id, Side: side, Type: num(m, "type"),
			X1: num(m, "x1"), Y1: num(m, "y1"), X2: num(m, "x2"), Y2: num(m, "y2"),
			Stroke: num(m, "stroke"), Fill: num(m, "fill"), Value: num(m, "value"), Shape: num(m, "shape"),
			AngleStart: num(m, "angleStart"), AngleEnd: num(m, "angleEnd"), Closed: num(m, "closed"),
		})
	}
	return out
}

// restoreDisplayFromBackup posts a backup's saved screen settings (splash, contrast,
// saver timeout, and the custom screen layout) straight to the controller, instead of
// going through the configurator's own restore page - the one piece of a restore this
// app can redo entirely on its own, with a format it already builds and tests elsewhere
// (saveDisplayLayout uses the same endpoint). The backup's "display" section has three
// fields scaled down to match the configurator's own restore-file format (see the
// "display" entry in board.go's `sections`); scale them back up before sending, since
// /api/setDisplayOptions expects the same units /api/getDisplayOptions returns.
func restoreDisplayFromBackup(ctx context.Context, backupDir string) error {
	raw, err := os.ReadFile(filepath.Join(backupDir, "settings.gp2040"))
	if err != nil {
		return errors.New("could not read that backup file")
	}
	var all obj
	if json.Unmarshal(raw, &all) != nil {
		return errors.New("that backup file is not readable")
	}
	disp, ok := all["display"].(obj)
	if !ok {
		return errors.New("that backup has no screen settings saved")
	}
	mul(disp, "splashDuration", 1000)
	mul(disp, "splashTextDuration", 1000)
	mul(disp, "displaySaverTimeout", 60000)
	return boardPost(ctx, "/api/setDisplayOptions", disp)
}

// saveDisplayLayout writes both sides' pictures back, switching the controller into
// "custom defined" mode (the only mode the firmware draws from saved bytes rather than
// a name baked into the firmware). It reads the controller's full current display
// settings first and only changes the layout fields, so nothing else (splash, saver,
// contrast...) is touched.
// history turns the input history line on or off along with the save; nil leaves it alone.
func saveDisplayLayout(ctx context.Context, elemsA, elemsB []DispElem, history *bool) error {
	if len(elemsA) > customLayoutMaxElements || len(elemsB) > customLayoutMaxElements {
		return errors.New("that is more buttons than the screen can hold")
	}
	doc, err := getObj(ctx, "/api/getDisplayOptions")
	if err != nil {
		return err
	}
	if _, ok := doc["customLayoutA"]; !ok {
		return errors.New("this controller's firmware is too old for a custom screen layout; update to v0.8.0 or newer first")
	}
	doc["buttonLayout"] = buttonLayoutCustomDefinedA
	doc["buttonLayoutRight"] = buttonLayoutCustomDefinedB
	doc["customLayoutA"] = encodeLayout(elemsA)
	doc["customLayoutB"] = encodeLayout(elemsB)
	if history != nil {
		doc["inputHistoryEnabled"] = *history
		if n, _ := doc["inputHistoryLength"].(float64); *history && n < 1 {
			doc["inputHistoryLength"] = 21 // the firmware's own default, a full row
		}
	}
	return boardPost(ctx, "/api/setDisplayOptions", doc)
}

// loadPreset reads back the elements GP2040-CE's own firmware draws for one of its named
// screen layouts (indices into buttonLayoutPresets / buttonLayoutRightPresets), so the
// editor can open already filled in - a starting point to drag, resize and add to, rather
// than a blank screen. The firmware only computes those elements for whichever layout is
// currently active, so this briefly switches the controller to the chosen preset to read
// it, then switches straight back to exactly what was active before - the same way
// saveDisplayLayout leaves everything but the layout fields untouched. So nothing is
// actually changed on the controller by picking a preset; only Save (saveDisplayLayout)
// does that. The screen may blink to the preset and back during the read.
// loadPresetMaxID is a generous sanity bound on the numeric IDs the UI can ask for here. The
// real list of valid IDs comes from the browser, which reads them straight out of the
// embedded configurator's own Display Configuration page, so there's no fixed list to check
// against on this end anymore - this just catches anything wildly out of range.
const loadPresetMaxID = 99

func loadPreset(ctx context.Context, idA, idB int) (*DisplayData, error) {
	if idA < 0 || idA > loadPresetMaxID || idB < 0 || idB > loadPresetMaxID {
		return nil, errors.New("that is not a layout this version of the Toolkit knows about")
	}
	doc, err := getObj(ctx, "/api/getDisplayOptions")
	if err != nil {
		return nil, err
	}
	if _, ok := doc["customLayoutA"]; !ok {
		return nil, errors.New("this controller's firmware is too old for a custom screen layout; update to v0.8.0 or newer first")
	}
	wasA, hadA := doc["buttonLayout"]
	wasB, hadB := doc["buttonLayoutRight"]
	doc["buttonLayout"] = idA
	doc["buttonLayoutRight"] = idB
	if err := boardPost(ctx, "/api/setDisplayOptions", doc); err != nil {
		return nil, err
	}
	d, err := loadDisplay(ctx)
	// Restore the controller's own display mode regardless of whether the read above
	// succeeded, so a failed read never leaves the board switched to the preview. If the
	// firmware didn't report a prior value for some reason, leave that field alone rather
	// than posting a null back.
	if hadA {
		doc["buttonLayout"] = wasA
	}
	if hadB {
		doc["buttonLayoutRight"] = wasB
	}
	if hadA || hadB {
		if rerr := boardPost(ctx, "/api/setDisplayOptions", doc); rerr != nil && err == nil {
			err = rerr
		}
	}
	return d, err
}

func truthy(v any) bool {
	f, _ := v.(float64)
	b, _ := v.(bool)
	return b || f != 0
}

// statusLine rebuilds the line of text GP2040-CE prints across the top of the button screen
// (ButtonLayoutScreen::generateHeader), which covers the top 8 rows of the layout. The parts
// that depend on a console connection, turbo speed, macros or a profile's name are left out.
func statusLine(disp, gp obj) string {
	if gp == nil {
		return ""
	}
	pick := func(k string, names map[int]string) string {
		f, _ := gp[k].(float64)
		return names[int(f)]
	}
	var s string
	if truthy(disp["inputMode"]) {
		s += pick("inputMode", map[int]string{0: "XINPUT", 1: "SWITCH", 2: "PS3", 3: "HID-KB", 4: "PS4   ", 5: "XBON*", 6: "GEN/MD",
			7: "NGMINI", 8: "PCE/TG", 9: "EGRET", 10: "ASTRO", 11: "PSC", 12: "OGXBOX", 13: "PS5", 14: "USBHID", 15: "SWPRO", 17: "SINPUT", 19: "SW2PRO"})
	}
	if truthy(disp["dpadMode"]) {
		s += pick("dpadMode", map[int]string{0: " D", 1: " L", 2: " R"})
	}
	if truthy(disp["socdMode"]) {
		s += pick("socdMode", map[int]string{0: " SOCD-U", 1: " SOCD-N", 2: " SOCD-L", 3: " SOCD-F", 4: " SOCD-X", 5: " SOCD-1", 6: " SOCD-2", 7: " SOCD-3", 8: " SOCD-4"})
	}
	if f, ok := gp["profileNumber"].(float64); ok && truthy(disp["profileMode"]) {
		s += fmt.Sprintf(" %d", int(f))
	}
	return strings.TrimSpace(s)
}

// decodeLayout is encodeLayout in reverse: a backup's saved custom layout back into elements.
func decodeLayout(b64, side string) []DispElem {
	raw, err := base64.StdEncoding.DecodeString(b64)
	if err != nil {
		return nil
	}
	var out []DispElem
	for i := 0; i+customLayoutElementBytes <= len(raw); i += customLayoutElementBytes {
		b := raw[i : i+customLayoutElementBytes]
		w := func(n int) int { return int(b[n]) | int(b[n+1])<<8 }
		out = append(out, DispElem{
			ID: side + strconv.Itoa(len(out)), Side: side, Type: int(b[0]),
			X1: int(b[1]), Y1: int(b[2]), X2: int(b[3]), Y2: int(b[4]),
			Stroke: int(b[5] & 1), Fill: int(b[5] >> 1 & 3), Shape: int(b[5] >> 3 & 7), Closed: int(b[5] >> 6 & 1),
			Value: w(6), AngleStart: w(8), AngleEnd: w(10),
		})
	}
	return withoutStandIn(out)
}

// backupLayout reads the screen layout inside a backup, for the picture shown before it is
// restored. It only reads the backup's own files; the controller is not touched.
func backupLayout(dir string) (*DisplayData, error) {
	raw, err := os.ReadFile(filepath.Join(dir, "settings.gp2040"))
	var all obj
	if err != nil || json.Unmarshal(raw, &all) != nil {
		return nil, errors.New("That backup file is not readable.")
	}
	disp, ok := all["display"].(obj)
	if !ok {
		return nil, errors.New("This backup has no screen settings saved.")
	}
	gp, _ := all["gamepad"].(obj)
	d := &DisplayData{Supported: true, Header: statusLine(disp, gp), History: truthy(disp["inputHistoryEnabled"])}
	idA, _ := disp["buttonLayout"].(float64)
	idB, _ := disp["buttonLayoutRight"].(float64)
	customA, customB := int(idA) == buttonLayoutCustomDefinedA, int(idB) == buttonLayoutCustomDefinedB
	var lr layoutsResp
	if !customA || !customB {
		raw, err := os.ReadFile(filepath.Join(dir, "screen-layout.json"))
		if err != nil || json.Unmarshal(raw, &lr) != nil {
			return nil, errors.New("No picture for this one: it uses a built-in layout, and older backups only saved its name. It can still be restored.")
		}
	}
	d.ElementsA = sortedElems(lr.DisplayLayouts.ButtonLayout, "A")
	d.ElementsB = sortedElems(lr.DisplayLayouts.ButtonLayoutRight, "B")
	if customA {
		s, _ := disp["customLayoutA"].(string)
		d.ElementsA = decodeLayout(s, "A")
	}
	if customB {
		s, _ := disp["customLayoutB"].(string)
		d.ElementsB = decodeLayout(s, "B")
	}
	return d, nil
}
