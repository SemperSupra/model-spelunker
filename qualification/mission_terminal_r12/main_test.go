package main
import (
 "os"
 "path/filepath"
 "strings"
 "testing"
)
func TestExpectedTaskContract(t *testing.T) {
 if len(arms)!=7||len(accepted)!=7 {t.Fatal("task denominator drift")}
 if strings.Count(original,"total -= value")!=1 {t.Fatal("original task identity drift")}
 if strings.Count(corrected,"total += value")!=1 {t.Fatal("corrected task identity drift")}
 if original==corrected {t.Fatal("no original effect")}
 if sha([]byte(original))==sha([]byte(corrected)){t.Fatal("same digest for distinct effects")}
}
func TestTamperedArchiveRejectedBeforeParsing(t *testing.T) {
 p:=filepath.Join(t.TempDir(),"fake.tar.gz")
 if e:=os.WriteFile(p,[]byte("pretend model success"),0600);e!=nil{t.Fatal(e)}
 _,_,_,e:=loadArchive(p)
 if e==nil||!strings.Contains(e.Error(),"digest mismatch"){t.Fatalf("expected source digest HOLD, got %v",e)}
}
func TestEmptyOrSelfReportedVerdictRejected(t *testing.T){
 _,e:=review(Observation{Schema:"r10-native-pi-typed-tool/v1"},Verdict{},"")
 if e==nil {t.Fatal("self-reported process exit must not imply acceptance")}
}
func TestNoProductAuthority(t *testing.T) {
 if archiveSHA=="" || len(archiveSHA)!=64 {t.Fatal("archive identity incomplete")}
 if sourceRun!=48059224645 {t.Fatal("historical run changed")}
}
