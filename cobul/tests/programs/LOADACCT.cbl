       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOADACCT.
      * Loads CardDemo's account data (300-byte lines, key in the first
      * 11 bytes) into the indexed file CBACT01C reads.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO INFILE
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-IN-STATUS.
           SELECT OUT-FILE ASSIGN TO ACCTFILE
               ORGANIZATION IS INDEXED
               ACCESS MODE IS SEQUENTIAL
               RECORD KEY IS OUT-KEY
               FILE STATUS IS WS-OUT-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC           PIC X(300).
       FD  OUT-FILE.
       01  OUT-REC.
           05  OUT-KEY      PIC 9(11).
           05  FILLER       PIC X(289).
       WORKING-STORAGE SECTION.
       01  WS-IN-STATUS     PIC XX.
       01  WS-OUT-STATUS    PIC XX.
       01  WS-COUNT         PIC 9(5) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           OPEN OUTPUT OUT-FILE
           PERFORM UNTIL WS-IN-STATUS NOT = '00'
               READ IN-FILE
                   NOT AT END
                       MOVE IN-REC TO OUT-REC
                       WRITE OUT-REC
                       ADD 1 TO WS-COUNT
               END-READ
           END-PERFORM
           CLOSE IN-FILE OUT-FILE
           DISPLAY 'LOADED ' WS-COUNT
           STOP RUN.
