       IDENTIFICATION DIVISION.
       PROGRAM-ID. PERMIT.
      * A request for a garden plot: one form, its fields looked at one
      * after the other.  A field that is wrong sets one flag for all of
      * them, and only the first says so in the message.  What the
      * permit costs is worked out when nothing was wrong: no field put
      * right by itself is seen to change anything.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  FORM.
           05 F-PLOT           PIC X(4).
           05 F-STREET         PIC X(6).
           05 F-OWNER          PIC X(6).
           05 F-BED-LENGTH     PIC X(3).
           05 F-BED-WIDTH      PIC X(3).
           05 F-TREES          PIC X(2).
           05 F-SHRUBS         PIC X(2).
           05 F-START-MONTH    PIC X(2).
           05 F-START-DAY      PIC X(2).
           05 F-END-MONTH      PIC X(2).
           05 F-END-DAY        PIC X(2).
           05 F-FENCED         PIC X(1).
           05 F-WATERED        PIC X(1).
           05 F-COMPOST        PIC X(1).
           05 F-SHARED         PIC X(1).
           05 F-WARDEN         PIC X(4).
       01  CHECKED             PIC X(6).
       01  CHECKED-DAY REDEFINES CHECKED.
           05 CHECKED-2        PIC 99.
           05 FILLER           PIC X(4).
       01  CHECKED-LEN         PIC 9.
       01  CHECKED-NAME        PIC X(12).
       01  WRONG-FLAG          PIC X VALUE 'N'.
           88 SOMETHING-WRONG  VALUE 'Y'.
       01  MESSAGE-LINE        PIC X(40) VALUE SPACES.
           88 NOTHING-SAID     VALUE SPACES.
       01  FEE                 PIC 9(5) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           ACCEPT FORM.
           MOVE F-PLOT TO CHECKED.
           MOVE 4 TO CHECKED-LEN.
           MOVE 'PLOT' TO CHECKED-NAME.
           PERFORM CHECK-NUMBER THRU CHECK-NUMBER-EXIT.
           MOVE F-STREET TO CHECKED.
           MOVE 6 TO CHECKED-LEN.
           MOVE 'STREET' TO CHECKED-NAME.
           PERFORM CHECK-TEXT THRU CHECK-TEXT-EXIT.
           MOVE F-OWNER TO CHECKED.
           MOVE 6 TO CHECKED-LEN.
           MOVE 'OWNER' TO CHECKED-NAME.
           PERFORM CHECK-TEXT THRU CHECK-TEXT-EXIT.
           MOVE F-BED-LENGTH TO CHECKED.
           MOVE 3 TO CHECKED-LEN.
           MOVE 'BED-LENGTH' TO CHECKED-NAME.
           PERFORM CHECK-NUMBER THRU CHECK-NUMBER-EXIT.
           MOVE F-BED-WIDTH TO CHECKED.
           MOVE 3 TO CHECKED-LEN.
           MOVE 'BED-WIDTH' TO CHECKED-NAME.
           PERFORM CHECK-NUMBER THRU CHECK-NUMBER-EXIT.
           MOVE F-TREES TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'TREES' TO CHECKED-NAME.
           PERFORM CHECK-NUMBER THRU CHECK-NUMBER-EXIT.
           MOVE F-SHRUBS TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'SHRUBS' TO CHECKED-NAME.
           PERFORM CHECK-NUMBER THRU CHECK-NUMBER-EXIT.
           MOVE F-START-MONTH TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'START-MONTH' TO CHECKED-NAME.
           PERFORM CHECK-MONTH THRU CHECK-MONTH-EXIT.
           MOVE F-START-DAY TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'START-DAY' TO CHECKED-NAME.
           PERFORM CHECK-DAY THRU CHECK-DAY-EXIT.
           MOVE F-END-MONTH TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'END-MONTH' TO CHECKED-NAME.
           PERFORM CHECK-MONTH THRU CHECK-MONTH-EXIT.
           MOVE F-END-DAY TO CHECKED.
           MOVE 2 TO CHECKED-LEN.
           MOVE 'END-DAY' TO CHECKED-NAME.
           PERFORM CHECK-DAY THRU CHECK-DAY-EXIT.
           MOVE F-FENCED TO CHECKED.
           MOVE 1 TO CHECKED-LEN.
           MOVE 'FENCED' TO CHECKED-NAME.
           PERFORM CHECK-YES-NO THRU CHECK-YES-NO-EXIT.
           MOVE F-WATERED TO CHECKED.
           MOVE 1 TO CHECKED-LEN.
           MOVE 'WATERED' TO CHECKED-NAME.
           PERFORM CHECK-YES-NO THRU CHECK-YES-NO-EXIT.
           MOVE F-COMPOST TO CHECKED.
           MOVE 1 TO CHECKED-LEN.
           MOVE 'COMPOST' TO CHECKED-NAME.
           PERFORM CHECK-YES-NO THRU CHECK-YES-NO-EXIT.
           MOVE F-SHARED TO CHECKED.
           MOVE 1 TO CHECKED-LEN.
           MOVE 'SHARED' TO CHECKED-NAME.
           PERFORM CHECK-YES-NO THRU CHECK-YES-NO-EXIT.
           MOVE F-WARDEN TO CHECKED.
           MOVE 4 TO CHECKED-LEN.
           MOVE 'WARDEN' TO CHECKED-NAME.
           PERFORM CHECK-TEXT THRU CHECK-TEXT-EXIT.
           IF SOMETHING-WRONG
              DISPLAY MESSAGE-LINE
           ELSE
              PERFORM WORK-OUT-FEE.
           STOP RUN.
       WORK-OUT-FEE.
           MOVE 10 TO FEE.
           IF F-TREES > '10' ADD 25 TO FEE.
           IF F-SHARED = 'Y' SUBTRACT 5 FROM FEE.
           IF F-END-MONTH < F-START-MONTH
              ADD 7 TO FEE.
           IF F-BED-LENGTH = F-BED-WIDTH
              ADD 1 TO FEE.
           DISPLAY 'FEE ' FEE.
       CHECK-TEXT.
           IF CHECKED = SPACES
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS MISSING' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-TEXT-EXIT
           END-IF.
           IF CHECKED(1:1) IS NOT ALPHABETIC-UPPER
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' MUST BE A NAME' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-TEXT-EXIT
           END-IF.
       CHECK-TEXT-EXIT.
           EXIT.
       CHECK-NUMBER.
           IF CHECKED = SPACES
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS MISSING' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-NUMBER-EXIT
           END-IF.
           IF CHECKED(1:CHECKED-LEN) IS NOT NUMERIC
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' MUST BE A NUMBER' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-NUMBER-EXIT
           END-IF.
       CHECK-NUMBER-EXIT.
           EXIT.
       CHECK-YES-NO.
           IF CHECKED = SPACES
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS MISSING' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-YES-NO-EXIT
           END-IF.
           IF CHECKED(1:1) NOT = 'Y' AND NOT = 'N'
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' MUST BE Y OR N' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-YES-NO-EXIT
           END-IF.
       CHECK-YES-NO-EXIT.
           EXIT.
       CHECK-MONTH.
           IF CHECKED = SPACES
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS MISSING' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-MONTH-EXIT
           END-IF.
           IF CHECKED(1:2) IS NOT NUMERIC
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' MUST BE A NUMBER' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-MONTH-EXIT
           END-IF.
           IF CHECKED-2 < 1 OR CHECKED-2 > 12
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS NO MONTH' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-MONTH-EXIT
           END-IF.
       CHECK-MONTH-EXIT.
           EXIT.
       CHECK-DAY.
           IF CHECKED = SPACES
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS MISSING' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-DAY-EXIT
           END-IF.
           IF CHECKED(1:2) IS NOT NUMERIC
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' MUST BE A NUMBER' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-DAY-EXIT
           END-IF.
           IF CHECKED-2 < 1 OR CHECKED-2 > 31
              SET SOMETHING-WRONG TO TRUE
              IF NOTHING-SAID
                 STRING CHECKED-NAME DELIMITED BY SPACE
                    ' IS NO DAY' DELIMITED BY SIZE
                    INTO MESSAGE-LINE
              END-IF
              GO TO CHECK-DAY-EXIT
           END-IF.
       CHECK-DAY-EXIT.
           EXIT.
