       IDENTIFICATION DIVISION.
       PROGRAM-ID. NONUMBER.
      * For follow.py: numbers that are no numbers.  The fields of the
      * record are worked with and compared whatever bytes they hold:
      * zero bytes, blanks, HIGH-VALUES (what an empty record holds).
      * Arithmetic takes an item that begins with HIGH-VALUE or
      * LOW-VALUE as more, or less, than any number of its size; a
      * comparison does not, nor does ADD of a whole number.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-ON-HAND       PIC 99.
           05 IN-ORDERED       PIC 99.
           05 IN-HELD          PIC 99.
           05 IN-PRICE         PIC 99.
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  WS-LEFT             PIC S99.
       01  WS-WORTH            PIC S9(4).
       01  WS-COUNT            PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           READ IN-FILE
           COMPUTE WS-LEFT = IN-ON-HAND - IN-ORDERED - IN-HELD
           IF WS-LEFT < 0
              DISPLAY 'SHORT'
           END-IF
           MULTIPLY IN-ON-HAND BY IN-PRICE GIVING WS-WORTH
           IF WS-WORTH > 500
              DISPLAY 'DEAR'
           END-IF
           ADD IN-HELD TO WS-COUNT
           IF WS-COUNT > 50
              DISPLAY 'MANY HELD'
           END-IF
           IF IN-ORDERED > IN-ON-HAND
              DISPLAY 'MORE ORDERED'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
