      *> Three amounts and a code of one card are looked at by the same
      *> two routines, one after the other: a routine says what it found
      *> in a flag of its own, and that is moved to the flag of the item
      *> it was performed for.  Only when all of them were looked at is
      *> it said which one is wrong, and the first that is says it.  What
      *> an outcome of SAY-IT waits for is what one of the calls of the
      *> routine found, not the last one: and it found what it found as
      *> a blank was made something else before (TAKE-CARD).
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CHECKS.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO "CARDS"
               ORGANIZATION LINE SEQUENTIAL
               FILE STATUS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CARD-FILE.
       01  CARD.
           05  C-WATER             PIC X(6).
           05  C-GAS               PIC X(6).
           05  C-LIGHT             PIC X(6).
           05  C-ZONE              PIC X(3).
       WORKING-STORAGE SECTION.
       01  CARD-ST                 PIC XX VALUE '00'.
       01  N-WATER                 PIC X(6).
       01  N-GAS                   PIC X(6).
       01  N-LIGHT                 PIC X(6).
       01  N-ZONE                  PIC X(3).
       01  LOOKED-AT               PIC X(6).
       01  FOUND-FLAG              PIC X.
           88  FOUND-RIGHT         VALUE LOW-VALUES.
           88  FOUND-WRONG         VALUE '0'.
           88  FOUND-BLANK         VALUE 'B'.
       01  F-WATER                 PIC X.
       01  F-GAS                   PIC X.
       01  F-LIGHT                 PIC X.
       01  F-ZONE                  PIC X.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           READ CARD-FILE
           IF CARD-ST NOT = '00'
              DISPLAY 'NO CARD'
              STOP RUN
           END-IF
           PERFORM TAKE-CARD
           MOVE N-WATER TO LOOKED-AT
           PERFORM LOOK-AT-NUMBER THRU LOOK-AT-NUMBER-EXIT
           MOVE FOUND-FLAG TO F-WATER
           MOVE N-GAS TO LOOKED-AT
           PERFORM LOOK-AT-NUMBER THRU LOOK-AT-NUMBER-EXIT
           MOVE FOUND-FLAG TO F-GAS
           MOVE N-LIGHT TO LOOKED-AT
           PERFORM LOOK-AT-NUMBER THRU LOOK-AT-NUMBER-EXIT
           MOVE FOUND-FLAG TO F-LIGHT
           MOVE N-ZONE TO LOOKED-AT
           PERFORM LOOK-AT-CODE THRU LOOK-AT-CODE-EXIT
           MOVE FOUND-FLAG TO F-ZONE
           PERFORM SAY-IT
           CLOSE CARD-FILE
           STOP RUN.
       TAKE-CARD.
           IF C-WATER = SPACES
              MOVE LOW-VALUES TO N-WATER
           ELSE
              MOVE C-WATER TO N-WATER
           END-IF
           IF C-GAS = SPACES
              MOVE LOW-VALUES TO N-GAS
           ELSE
              MOVE C-GAS TO N-GAS
           END-IF
           IF C-LIGHT = SPACES
              MOVE LOW-VALUES TO N-LIGHT
           ELSE
              MOVE C-LIGHT TO N-LIGHT
           END-IF
           IF C-ZONE = SPACES
              MOVE LOW-VALUES TO N-ZONE
           ELSE
              MOVE C-ZONE TO N-ZONE
           END-IF.
       LOOK-AT-NUMBER.
           SET FOUND-WRONG TO TRUE
           IF LOOKED-AT = LOW-VALUES
              SET FOUND-BLANK TO TRUE
              GO TO LOOK-AT-NUMBER-EXIT
           END-IF
           IF LOOKED-AT IS NOT NUMERIC
              GO TO LOOK-AT-NUMBER-EXIT
           END-IF
           SET FOUND-RIGHT TO TRUE.
       LOOK-AT-NUMBER-EXIT.
           EXIT.
       LOOK-AT-CODE.
           SET FOUND-WRONG TO TRUE
           IF LOOKED-AT(1:3) = LOW-VALUES
              SET FOUND-BLANK TO TRUE
              GO TO LOOK-AT-CODE-EXIT
           END-IF
           IF LOOKED-AT(1:1) IS NOT ALPHABETIC
              GO TO LOOK-AT-CODE-EXIT
           END-IF
           SET FOUND-RIGHT TO TRUE.
       LOOK-AT-CODE-EXIT.
           EXIT.
       SAY-IT.
           EVALUATE TRUE
              WHEN F-WATER = '0'
                 DISPLAY 'WATER IS NO NUMBER'
              WHEN F-WATER = 'B'
                 DISPLAY 'WATER IS MISSING'
              WHEN F-GAS = '0'
                 DISPLAY 'GAS IS NO NUMBER'
              WHEN F-GAS = 'B'
                 DISPLAY 'GAS IS MISSING'
              WHEN F-LIGHT = '0'
                 DISPLAY 'LIGHT IS NO NUMBER'
              WHEN F-LIGHT = 'B'
                 DISPLAY 'LIGHT IS MISSING'
              WHEN F-ZONE = '0'
                 DISPLAY 'ZONE IS NO CODE'
              WHEN F-ZONE = 'B'
                 DISPLAY 'ZONE IS MISSING'
              WHEN OTHER
                 DISPLAY 'ALL RIGHT'
           END-EVALUATE.
