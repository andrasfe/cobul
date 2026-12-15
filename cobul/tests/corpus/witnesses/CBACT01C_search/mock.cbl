000100******************************************************************
000200* PROGRAM     : CBACT01C.CBL
000300* Application : CardDemo
000400* Type        : BATCH COBOL Program
000500* FUNCTION    : READ THE ACCOUNT FILE AND WRITE INTO FILES.
000600******************************************************************
000700* Copyright Amazon.com, Inc. or its affiliates.
000800* All Rights Reserved.
000900*
001000* Licensed under the Apache License, Version 2.0 (the "License").
001100* You may not use this file except in compliance with the License.
001200* You may obtain a copy of the License at
001300*
001400*    http://www.apache.org/licenses/LICENSE-2.0
001500*
001600* Unless required by applicable law or agreed to in writing,
001700* software distributed under the License is distributed on an
001800* "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,
001900* either express or implied. See the License for the specific
002000* language governing permissions and limitations under the License
002100******************************************************************
       IDENTIFICATION DIVISION.
       PROGRAM-ID.    CBACT01C.
       AUTHOR.        AWS.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT MOCK-FILE ASSIGN TO
              'MOCKDATA'
              ORGANIZATION IS LINE SEQUENTIAL
              FILE STATUS IS MOCK-FILE-STATUS.
      *    SELECT ACCTFILE-FILE ASSIGN TO ACCTFILE
      *           ORGANIZATION IS INDEXED
      *           ACCESS MODE  IS SEQUENTIAL
      *           RECORD KEY   IS FD-ACCT-ID
      *           FILE STATUS  IS ACCTFILE-STATUS.
           SELECT ACCTFILE-FILE ASSIGN TO
              'ACCTFILE-FILE'
              ORGANIZATION IS INDEXED
              RECORD KEY IS FD-ACCT-ID
              FILE STATUS IS ACCTFILE-STATUS.
      *
      *    SELECT OUT-FILE ASSIGN TO OUTFILE
      *           ORGANIZATION IS SEQUENTIAL
      *           ACCESS MODE IS SEQUENTIAL
      *           FILE STATUS IS OUTFILE-STATUS.
           SELECT OUT-FILE ASSIGN TO
              'OUT-FILE'
              FILE STATUS IS OUTFILE-STATUS.
      *
      *    SELECT ARRY-FILE ASSIGN TO ARRYFILE
      *           ORGANIZATION IS SEQUENTIAL
      *           ACCESS MODE IS SEQUENTIAL
      *           FILE STATUS IS ARRYFILE-STATUS.
           SELECT ARRY-FILE ASSIGN TO
              'ARRY-FILE'
              FILE STATUS IS ARRYFILE-STATUS.
      *
      *    SELECT VBRC-FILE ASSIGN TO VBRCFILE
      *           ORGANIZATION IS SEQUENTIAL
      *           ACCESS MODE IS SEQUENTIAL
      *           FILE STATUS IS VBRCFILE-STATUS.
           SELECT VBRC-FILE ASSIGN TO
              'VBRC-FILE'
              FILE STATUS IS VBRCFILE-STATUS.
      *
       DATA DIVISION.
       FILE SECTION.
       FD MOCK-FILE.
       01 MOCK-FILE-RECORD     PIC X(80).

       FD  ACCTFILE-FILE.
       01  FD-ACCTFILE-REC.
           05 FD-ACCT-ID                        PIC 9(11).
           05 FD-ACCT-DATA                      PIC X(289).
       FD OUT-FILE.
       01 OUT-ACCT-REC.
          05  OUT-ACCT-ID                PIC 9(11).
          05  OUT-ACCT-ACTIVE-STATUS     PIC X(01).
          05  OUT-ACCT-CURR-BAL          PIC S9(10)V99.
          05  OUT-ACCT-CREDIT-LIMIT      PIC S9(10)V99.
          05  OUT-ACCT-CASH-CREDIT-LIMIT PIC S9(10)V99.
          05  OUT-ACCT-OPEN-DATE         PIC X(10).
          05  OUT-ACCT-EXPIRAION-DATE    PIC X(10).
          05  OUT-ACCT-REISSUE-DATE      PIC X(10).
          05  OUT-ACCT-CURR-CYC-CREDIT   PIC S9(10)V99.
          05  OUT-ACCT-CURR-CYC-DEBIT    PIC S9(10)V99
                                         USAGE IS COMP-3.
          05  OUT-ACCT-GROUP-ID          PIC X(10).
      *
       FD ARRY-FILE.
       01 ARR-ARRAY-REC.
          05  ARR-ACCT-ID                PIC 9(11).
          05  ARR-ACCT-BAL OCCURS 5  TIMES.
            10  ARR-ACCT-CURR-BAL        PIC S9(10)V99.
            10  ARR-ACCT-CURR-CYC-DEBIT  PIC S9(10)V99
                                         USAGE IS COMP-3.
          05  ARR-FILLER                 PIC X(04).
      *
       FD VBRC-FILE
                  RECORDING MODE IS V
                  RECORD IS VARYING IN SIZE
                  FROM 10 TO 80 DEPENDING
                  ON WS-RECD-LEN.
       01 VBR-REC                        PIC X(80).
       WORKING-STORAGE SECTION.

      * SPECTER MOCK INFRASTRUCTURE
       01 MOCK-RECORD.
           05 MOCK-OP-KEY        PIC X(30).
           05 MOCK-ALPHA-STATUS  PIC X(20).
           05 MOCK-NUM-STATUS    PIC S9(09).
           05 MOCK-FILLER        PIC X(21).
       01 MOCK-PENDING-RECORD.
           05 MOCK-PENDING-OP-KEY       PIC X(30).
           05 MOCK-PENDING-ALPHA-STATUS PIC X(20).
           05 MOCK-PENDING-NUM-STATUS   PIC S9(09).
           05 MOCK-PENDING-FILLER       PIC X(21).
       01 MOCK-PENDING-FLAG     PIC X VALUE 'N'.
       01 MOCK-EOF-FLAG         PIC X VALUE 'N'.
       01 MOCK-FILE-STATUS      PIC XX VALUE '00'.
      * SPECTER: consecutive SQL-FETCH counter for cursor
      *         loop termination (auto-set SQLCODE=100
      *         after threshold to break infinite loops).
       01 SPECTER-FETCH-CTR     PIC 9(04) COMP VALUE 0.

      * SPECTER COMMON STUBS
       01 DIBSTAT               PIC X(02) VALUE SPACES.
       01 SQLCODE               PIC S9(09) COMP VALUE 0.


      ****0************************************************************
      * SPECTER: COPY CVACT01Y inlined from CVACT01Y.cpy
      *
      *    Data-structure for  account entity (RECLN 300)
      *
       01 ACCOUNT-RECORD.
           05 ACCT-ID                           PIC 9(11).
           05 ACCT-ACTIVE-STATUS                PIC X(01).
           05 ACCT-CURR-BAL                     PIC S9(10)V99.
           05 ACCT-CREDIT-LIMIT                 PIC S9(10)V99.
           05 ACCT-CASH-CREDIT-LIMIT            PIC S9(10)V99.
           05 ACCT-OPEN-DATE                    PIC X(10).
           05 ACCT-EXPIRAION-DATE               PIC X(10).
           05 ACCT-REISSUE-DATE                 PIC X(10).
           05 ACCT-CURR-CYC-CREDIT              PIC S9(10)V99.
           05 ACCT-CURR-CYC-DEBIT               PIC S9(10)V99.
           05 ACCT-ADDR-ZIP                     PIC X(10).
           05 ACCT-GROUP-ID                     PIC X(10).
           05 FILLER                            PIC X(178).
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:59 CDT
      *
      * SPECTER: COPY CODATECN inlined from CODATECN.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.
      * All Rights Reserved.
      *
      * Licensed under the Apache License, Version 2.0 (the "License").
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at
      *
      *    http://www.apache.org/licenses/LICENSE-2.0
      *
      * Unless required by applicable law or agreed to in writing,
      * software distributed under the License is distributed on an
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,
      * either express or implied. See the License for the specific
      * language governing permissions and limitations under the License
      *
       01 CODATECN-REC.
           05 CODATECN-IN-REC.
           10 CODATECN-TYPE             PIC X.
       88 YYYYMMDD-IN           VALUE "1".
       88 YYYY-MM-DD-IN         VALUE "2".
           10 CODATECN-INP-DATE         PIC X(20).
           10 CODATECN-1INP REDEFINES CODATECN-INP-DATE.
           15 CODATECN-1YYYY    PIC XXXX.
           15 CODATECN-1MM      PIC XX.
           15 CODATECN-1DD      PIC XX.
           15 CODATECN-1FIL     PIC X(12).
           10 CODATECN-2INP REDEFINES CODATECN-INP-DATE.
           15 CODATECN-1O-YYYY  PIC XXXX.
           15 CODATECN-1I-S1    PIC X.
           15 CODATECN-1MM      PIC XX.
           15 CODATECN-1I-S2    PIC X.
           15 CODATECN-2YY      PIC XX.
           15 CODATECN-2FIL     PIC X(10).
           05 CODATECN-OUT-REC.
           10 CODATECN-OUTTYPE          PIC X.
       88 YYYY-MM-DD-OP         VALUE "1".
       88 YYYYMMDD-OP           VALUE "2".
           10 CODATECN-0UT-DATE         PIC X(20).
           10 CODATECN-1OUT REDEFINES CODATECN-0UT-DATE.
           15 CODATECN-1O-YYYY  PIC XXXX.
           15 CODATECN-1O-S1    PIC X.
           15 CODATECN-1O-MM    PIC XX.
           15 CODATECN-1O-S2    PIC X.
           15 CODATECN-1O-DD    PIC XX.
           15 CODATECN-1OFIl    PIC X(10).
           10 CODATECN-2OUT REDEFINES CODATECN-0UT-DATE.
           15 CODATECN-2O-YYYY  PIC XXXX.
           15 CODATECN-2O-MM    PIC XX.
           15 CODATECN-2O-DD    PIC XX.
           15 CODATECN-2OFIl    PIC X(12).
           05 CODATECN-ERROR-MSG        PIC X(38).
       01  ACCTFILE-STATUS.
           05  ACCTFILE-STAT1      PIC X.
           05  ACCTFILE-STAT2      PIC X.
       01  OUTFILE-STATUS.
           05  OUTFILE-STAT1       PIC X.
           05  OUTFILE-STAT2       PIC X.
       01  ARRYFILE-STATUS.
           05  ARRYFILE-STAT1      PIC X.
           05  ARRYFILE-STAT2      PIC X.
       01  VBRCFILE-STATUS.
           05  VBRCFILE-STAT1      PIC X.
           05  VBRCFILE-STAT2      PIC X.

       01  IO-STATUS.
           05  IO-STAT1            PIC X.
           05  IO-STAT2            PIC X.
       01  TWO-BYTES-BINARY        PIC 9(4) BINARY.
       01  TWO-BYTES-ALPHA         REDEFINES TWO-BYTES-BINARY.
           05  TWO-BYTES-LEFT      PIC X.
           05  TWO-BYTES-RIGHT     PIC X.
       01  IO-STATUS-04.
           05  IO-STATUS-0401      PIC 9   VALUE 0.
           05  IO-STATUS-0403      PIC 999 VALUE 0.

       01  APPL-RESULT             PIC S9(9)   COMP.
           88  APPL-AOK            VALUE 0.
           88  APPL-EOF            VALUE 16.

       01  END-OF-FILE             PIC X(01)    VALUE 'N'.
       01  ABCODE                  PIC S9(9) BINARY.
       01  TIMING                  PIC S9(9) BINARY.
       01  WS-RECD-LEN             PIC  9(04).
       01 VBRC-REC1.
          05  VB1-ACCT-ID                PIC 9(11).
          05  VB1-ACCT-ACTIVE-STATUS     PIC X(01).
       01 VBRC-REC2.
          05  VB2-ACCT-ID                PIC 9(11).
          05  VB2-ACCT-CURR-BAL          PIC S9(10)V99.
          05  VB2-ACCT-CREDIT-LIMIT      PIC S9(10)V99.
          05  VB2-ACCT-REISSUE-YYYY      PIC X(04).
       01 WS-ACCT-REISSUE-DATE.
          05  WS-ACCT-REISSUE-YYYY       PIC X(04).
          05  WS-FILLER-1                PIC X(01).
          05  WS-ACCT-REISSUE-MM         PIC X(02).
          05  WS-FILLER-2                PIC X(01).
          05  WS-ACCT-REISSUE-DD         PIC X(02).
       01 WS-REISSUE-DATE REDEFINES WS-ACCT-REISSUE-DATE  PIC X(10).

      *****************************************************************
       PROCEDURE DIVISION.
           OPEN INPUT MOCK-FILE.
           PERFORM SPECTER-READ-INIT-VARS.
           DISPLAY 'START OF EXECUTION OF PROGRAM CBACT01C'.
           PERFORM 0000-ACCTFILE-OPEN.
           PERFORM 2000-OUTFILE-OPEN.
           PERFORM 3000-ARRFILE-OPEN.
           PERFORM 4000-VBRFILE-OPEN.

           PERFORM UNTIL END-OF-FILE = 'Y'
               IF  END-OF-FILE = 'N'
           DISPLAY '@@B:1:T'
                   PERFORM 1000-ACCTFILE-GET-NEXT
                   IF  END-OF-FILE = 'N'
           DISPLAY '@@B:2:T'
                       DISPLAY ACCOUNT-RECORD
           ELSE
           DISPLAY '@@B:2:F'
                   END-IF
           ELSE
           DISPLAY '@@B:1:F'
               END-IF
           END-PERFORM.

           PERFORM 9000-ACCTFILE-CLOSE.

           DISPLAY 'END OF EXECUTION OF PROGRAM CBACT01C'.

           CLOSE MOCK-FILE
           GOBACK.

      *****************************************************************
      * I/O ROUTINES TO ACCESS A KSDS, VSAM DATA SET...               *
      *****************************************************************
       1000-ACCTFILE-GET-NEXT.
           DISPLAY 'SPECTER-TRACE:1000-ACCTFILE-GET-NEXT'.
      *    READ ACCTFILE-FILE INTO ACCOUNT-RECORD.
           DISPLAY 'SPECTER-MOCK:READ:ACCTFILE-FILE'
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:3:T'
              MOVE '10' TO MOCK-ALPHA-STATUS
              MOVE 10 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:3:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO ACCTFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.
           IF  ACCTFILE-STATUS = '00'
           DISPLAY '@@B:4:T'
               MOVE 0 TO APPL-RESULT
               INITIALIZE ARR-ARRAY-REC
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1100-D'
               PERFORM 1100-DISPLAY-ACCT-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1300-P'
               PERFORM 1300-POPUL-ACCT-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1350-W'
               PERFORM 1350-WRITE-ACCT-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1400-P'
               PERFORM 1400-POPUL-ARRAY-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1450-W'
               PERFORM 1450-WRITE-ARRY-RECORD
               INITIALIZE VBRC-REC1
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1500-P'
               PERFORM 1500-POPUL-VBRC-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1550-W'
               PERFORM 1550-WRITE-VB1-RECORD
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=1575-W'
               PERFORM 1575-WRITE-VB2-RECORD
           ELSE
           DISPLAY '@@B:4:F'
               IF  ACCTFILE-STATUS = '10'
           DISPLAY '@@B:5:T'
                   MOVE 16 TO APPL-RESULT
               ELSE
           DISPLAY '@@B:5:F'
                   MOVE 12 TO APPL-RESULT
               END-IF
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:6:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:6:F'
               IF  APPL-EOF
           DISPLAY '@@B:7:T'
                   MOVE 'Y' TO END-OF-FILE
               ELSE
           DISPLAY '@@B:7:F'
                   DISPLAY 'ERROR READING ACCOUNT FILE'
                   MOVE ACCTFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=9910-D'
                   PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1000-ACCTFILE-GET-NEXT:TO=9999-A'
                   PERFORM 9999-ABEND-PROGRAM
               END-IF
           END-IF
           EXIT.
      *---------------------------------------------------------------*
       1100-DISPLAY-ACCT-RECORD.
           DISPLAY 'SPECTER-TRACE:1100-DISPLAY-ACCT-RECORD'.
           DISPLAY 'ACCT-ID                 :'   ACCT-ID
           DISPLAY 'ACCT-ACTIVE-STATUS      :'   ACCT-ACTIVE-STATUS
           DISPLAY 'ACCT-CURR-BAL           :'   ACCT-CURR-BAL
           DISPLAY 'ACCT-CREDIT-LIMIT       :'   ACCT-CREDIT-LIMIT
           DISPLAY 'ACCT-CASH-CREDIT-LIMIT  :'   ACCT-CASH-CREDIT-LIMIT
           DISPLAY 'ACCT-OPEN-DATE          :'   ACCT-OPEN-DATE
           DISPLAY 'ACCT-EXPIRAION-DATE     :'   ACCT-EXPIRAION-DATE
           DISPLAY 'ACCT-REISSUE-DATE       :'   ACCT-REISSUE-DATE
           DISPLAY 'ACCT-CURR-CYC-CREDIT    :'   ACCT-CURR-CYC-CREDIT
           DISPLAY 'ACCT-CURR-CYC-DEBIT     :'   ACCT-CURR-CYC-DEBIT
           DISPLAY 'ACCT-GROUP-ID           :'   ACCT-GROUP-ID
           DISPLAY '-------------------------------------------------'
           EXIT.
      *---------------------------------------------------------------*
       1300-POPUL-ACCT-RECORD.
           DISPLAY 'SPECTER-TRACE:1300-POPUL-ACCT-RECORD'.
           MOVE   ACCT-ID                 TO   OUT-ACCT-ID.
           MOVE   ACCT-ACTIVE-STATUS      TO   OUT-ACCT-ACTIVE-STATUS.
           MOVE   ACCT-CURR-BAL           TO   OUT-ACCT-CURR-BAL.
           MOVE   ACCT-CREDIT-LIMIT       TO   OUT-ACCT-CREDIT-LIMIT.
           MOVE   ACCT-CASH-CREDIT-LIMIT  TO OUT-ACCT-CASH-CREDIT-LIMIT.
           MOVE   ACCT-OPEN-DATE          TO   OUT-ACCT-OPEN-DATE.
           MOVE   ACCT-EXPIRAION-DATE     TO   OUT-ACCT-EXPIRAION-DATE.
           MOVE   ACCT-REISSUE-DATE       TO   CODATECN-INP-DATE
                                               WS-REISSUE-DATE.
           MOVE   '2'                     TO   CODATECN-TYPE.
           MOVE   '2'                     TO   CODATECN-OUTTYPE.

      *---------------------------------------------------------------*
      *CALL ASSEMBLER PROGRAM FOR DATE FORMATTING                     *
      *---------------------------------------------------------------*
      *    CALL 'COBDATFT'       USING CODATECN-REC.
           DISPLAY 'SPECTER-MOCK:CALL:COBDATFT'
           DISPLAY 'SPECTER-CALL:FROM=1300-POPUL-ACCT-RECORD:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:8:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:8:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1300-POPUL-ACCT-RECORD:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.

           MOVE   CODATECN-0UT-DATE       TO   OUT-ACCT-REISSUE-DATE.

           MOVE   ACCT-CURR-CYC-CREDIT    TO   OUT-ACCT-CURR-CYC-CREDIT.
           IF  ACCT-CURR-CYC-DEBIT EQUAL TO ZERO
           DISPLAY '@@B:9:T'
               MOVE 2525.00         TO   OUT-ACCT-CURR-CYC-DEBIT
           ELSE
           DISPLAY '@@B:9:F'
           END-IF.
           MOVE   ACCT-GROUP-ID           TO   OUT-ACCT-GROUP-ID.
           EXIT.
      *---------------------------------------------------------------*
       1350-WRITE-ACCT-RECORD.
           DISPLAY 'SPECTER-TRACE:1350-WRITE-ACCT-RECORD'.
      *    WRITE OUT-ACCT-REC.
           DISPLAY 'SPECTER-MOCK:WRITE:OUT-ACCT-REC'
           DISPLAY 'SPECTER-CALL:FROM=1350-WRITE-ACCT-RECORD:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:10:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:10:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1350-WRITE-ACCT-RECORD:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           IF OUTFILE-STATUS NOT = '00' AND OUTFILE-STATUS NOT = '10'
           DISPLAY '@@B:11:T'
              DISPLAY 'ACCOUNT FILE WRITE STATUS IS:'  OUTFILE-STATUS
              MOVE OUTFILE-STATUS  TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1350-WRITE-ACCT-RECORD:TO=9910-D'
              PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1350-WRITE-ACCT-RECORD:TO=9999-A'
              PERFORM 9999-ABEND-PROGRAM
           ELSE
           DISPLAY '@@B:11:F'
           END-IF.
           EXIT.
      *---------------------------------------------------------------*
       1400-POPUL-ARRAY-RECORD.
           DISPLAY 'SPECTER-TRACE:1400-POPUL-ARRAY-RECORD'.
           MOVE   ACCT-ID         TO   ARR-ACCT-ID.
           MOVE   ACCT-CURR-BAL   TO   ARR-ACCT-CURR-BAL(1).
           MOVE   1005.00         TO   ARR-ACCT-CURR-CYC-DEBIT(1).
           MOVE   ACCT-CURR-BAL   TO   ARR-ACCT-CURR-BAL(2).
           MOVE   1525.00         TO   ARR-ACCT-CURR-CYC-DEBIT(2).
           MOVE   -1025.00        TO   ARR-ACCT-CURR-BAL(3).
           MOVE   -2500.00        TO   ARR-ACCT-CURR-CYC-DEBIT(3).
           EXIT.
      *---------------------------------------------------------------*
       1450-WRITE-ARRY-RECORD.
           DISPLAY 'SPECTER-TRACE:1450-WRITE-ARRY-RECORD'.
      *    WRITE ARR-ARRAY-REC.
           DISPLAY 'SPECTER-MOCK:WRITE:ARR-ARRAY-REC'
           DISPLAY 'SPECTER-CALL:FROM=1450-WRITE-ARRY-RECORD:TO=SPECTE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:12:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:12:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1450-WRITE-ARRY-RECORD:TO=SPECTE'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           IF ARRYFILE-STATUS NOT = '00'
                        AND ARRYFILE-STATUS NOT = '10'
           DISPLAY '@@B:13:T'
              DISPLAY 'ACCOUNT FILE WRITE STATUS IS:'
                                        ARRYFILE-STATUS
              MOVE ARRYFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1450-WRITE-ARRY-RECORD:TO=9910-D'
              PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1450-WRITE-ARRY-RECORD:TO=9999-A'
              PERFORM 9999-ABEND-PROGRAM
           ELSE
           DISPLAY '@@B:13:F'
           END-IF.
           EXIT.
      *---------------------------------------------------------------*
       1500-POPUL-VBRC-RECORD.
           DISPLAY 'SPECTER-TRACE:1500-POPUL-VBRC-RECORD'.
           MOVE   ACCT-ID            TO VB1-ACCT-ID
                                        VB2-ACCT-ID.
           MOVE   ACCT-ACTIVE-STATUS TO VB1-ACCT-ACTIVE-STATUS.
           MOVE   ACCT-CURR-BAL           TO  VB2-ACCT-CURR-BAL.
           MOVE   ACCT-CREDIT-LIMIT       TO  VB2-ACCT-CREDIT-LIMIT.
           MOVE   WS-ACCT-REISSUE-YYYY    TO  VB2-ACCT-REISSUE-YYYY.
           DISPLAY 'VBRC-REC1:' VBRC-REC1.
           DISPLAY 'VBRC-REC2:' VBRC-REC2.
           EXIT.
      *---------------------------------------------------------------*
       1550-WRITE-VB1-RECORD.
           DISPLAY 'SPECTER-TRACE:1550-WRITE-VB1-RECORD'.
           MOVE 12 TO WS-RECD-LEN.
           MOVE VBRC-REC1 TO VBR-REC(1:WS-RECD-LEN).
      *    WRITE VBR-REC.
           DISPLAY 'SPECTER-MOCK:WRITE:VBR-REC'
           DISPLAY 'SPECTER-CALL:FROM=1550-WRITE-VB1-RECORD:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:14:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:14:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1550-WRITE-VB1-RECORD:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           IF VBRCFILE-STATUS NOT = '00'
                        AND VBRCFILE-STATUS NOT = '10'
           DISPLAY '@@B:15:T'
              DISPLAY 'ACCOUNT FILE WRITE STATUS IS:'
                                        VBRCFILE-STATUS
              MOVE VBRCFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1550-WRITE-VB1-RECORD:TO=9910-DI'
              PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1550-WRITE-VB1-RECORD:TO=9999-AB'
              PERFORM 9999-ABEND-PROGRAM
           ELSE
           DISPLAY '@@B:15:F'
           END-IF.
           EXIT.
      *---------------------------------------------------------------*
       1575-WRITE-VB2-RECORD.
           DISPLAY 'SPECTER-TRACE:1575-WRITE-VB2-RECORD'.
           MOVE 39 TO WS-RECD-LEN.
           MOVE VBRC-REC2 TO VBR-REC(1:WS-RECD-LEN).
      *    WRITE VBR-REC.
           DISPLAY 'SPECTER-MOCK:WRITE:VBR-REC'
           DISPLAY 'SPECTER-CALL:FROM=1575-WRITE-VB2-RECORD:TO=SPECTER'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:16:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:16:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=1575-WRITE-VB2-RECORD:TO=SPECTER'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS.

           IF VBRCFILE-STATUS NOT = '00'
                        AND VBRCFILE-STATUS NOT = '10'
           DISPLAY '@@B:17:T'
              DISPLAY 'ACCOUNT FILE WRITE STATUS IS:'
                                        VBRCFILE-STATUS
              MOVE VBRCFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1575-WRITE-VB2-RECORD:TO=9910-DI'
              PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=1575-WRITE-VB2-RECORD:TO=9999-AB'
              PERFORM 9999-ABEND-PROGRAM
           ELSE
           DISPLAY '@@B:17:F'
           END-IF.
           EXIT.
      *---------------------------------------------------------------*
       0000-ACCTFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:0000-ACCTFILE-OPEN'.
           MOVE 8 TO APPL-RESULT.
      *    OPEN INPUT ACCTFILE-FILE
           DISPLAY 'SPECTER-MOCK:OPEN:ACCTFILE-FILE'
           DISPLAY 'SPECTER-CALL:FROM=0000-ACCTFILE-OPEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:18:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:18:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO ACCTFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=0000-ACCTFILE-OPEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS
           IF  ACCTFILE-STATUS = '00'
           DISPLAY '@@B:19:T'
               MOVE 0 TO APPL-RESULT
           ELSE
           DISPLAY '@@B:19:F'
               MOVE 12 TO APPL-RESULT
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:20:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:20:F'
               DISPLAY 'ERROR OPENING ACCTFILE'
               MOVE ACCTFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=0000-ACCTFILE-OPEN:TO=9910-DISPL'
               PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=0000-ACCTFILE-OPEN:TO=9999-ABEND'
               PERFORM 9999-ABEND-PROGRAM
           END-IF
           EXIT.
       2000-OUTFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:2000-OUTFILE-OPEN'.
           MOVE 8 TO APPL-RESULT.
      *    OPEN OUTPUT OUT-FILE
           DISPLAY 'SPECTER-MOCK:OPEN:OUT-FILE'
           DISPLAY 'SPECTER-CALL:FROM=2000-OUTFILE-OPEN:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:21:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:21:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO OUTFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=2000-OUTFILE-OPEN:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS
           IF   OUTFILE-STATUS = '00'
           DISPLAY '@@B:22:T'
               MOVE 0 TO APPL-RESULT
           ELSE
           DISPLAY '@@B:22:F'
               MOVE 12 TO APPL-RESULT
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:23:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:23:F'
               DISPLAY 'ERROR OPENING OUTFILE'  OUTFILE-STATUS
               MOVE  OUTFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=2000-OUTFILE-OPEN:TO=9910-DISPLA'
               PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=2000-OUTFILE-OPEN:TO=9999-ABEND-'
               PERFORM 9999-ABEND-PROGRAM
           END-IF
           EXIT.
      *---------------------------------------------------------------*
       3000-ARRFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:3000-ARRFILE-OPEN'.
           MOVE 8 TO APPL-RESULT.
      *    OPEN OUTPUT ARRY-FILE
           DISPLAY 'SPECTER-MOCK:OPEN:ARRY-FILE'
           DISPLAY 'SPECTER-CALL:FROM=3000-ARRFILE-OPEN:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:24:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:24:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO ARRYFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=3000-ARRFILE-OPEN:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS
           IF   ARRYFILE-STATUS = '00'
           DISPLAY '@@B:25:T'
               MOVE 0 TO APPL-RESULT
           ELSE
           DISPLAY '@@B:25:F'
               MOVE 12 TO APPL-RESULT
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:26:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:26:F'
               DISPLAY 'ERROR OPENING ARRAYFILE'  ARRYFILE-STATUS
               MOVE  ARRYFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=3000-ARRFILE-OPEN:TO=9910-DISPLA'
               PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=3000-ARRFILE-OPEN:TO=9999-ABEND-'
               PERFORM 9999-ABEND-PROGRAM
           END-IF
           EXIT.
      *---------------------------------------------------------------*
       4000-VBRFILE-OPEN.
           DISPLAY 'SPECTER-TRACE:4000-VBRFILE-OPEN'.
           MOVE 8 TO APPL-RESULT.
      *    OPEN OUTPUT VBRC-FILE
           DISPLAY 'SPECTER-MOCK:OPEN:VBRC-FILE'
           DISPLAY 'SPECTER-CALL:FROM=4000-VBRFILE-OPEN:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:27:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:27:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO VBRCFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=4000-VBRFILE-OPEN:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS
           IF   VBRCFILE-STATUS = '00'
           DISPLAY '@@B:28:T'
               MOVE 0 TO APPL-RESULT
           ELSE
           DISPLAY '@@B:28:F'
               MOVE 12 TO APPL-RESULT
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:29:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:29:F'
               DISPLAY 'ERROR OPENING VBRC FILE'  VBRCFILE-STATUS
               MOVE  VBRCFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=4000-VBRFILE-OPEN:TO=9910-DISPLA'
               PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=4000-VBRFILE-OPEN:TO=9999-ABEND-'
               PERFORM 9999-ABEND-PROGRAM
           END-IF
           EXIT.
      *---------------------------------------------------------------*
       9000-ACCTFILE-CLOSE.
           DISPLAY 'SPECTER-TRACE:9000-ACCTFILE-CLOSE'.
           ADD 8 TO ZERO GIVING APPL-RESULT.
      *    CLOSE ACCTFILE-FILE
           DISPLAY 'SPECTER-MOCK:CLOSE:ACCTFILE-FILE'
           DISPLAY 'SPECTER-CALL:FROM=9000-ACCTFILE-CLOSE:TO=SPECTER-N'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:30:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:30:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS TO ACCTFILE-STATUS
           DISPLAY 'SPECTER-CALL:FROM=9000-ACCTFILE-CLOSE:TO=SPECTER-A'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           DISPLAY 'SPECTER-STATUS:' MOCK-ALPHA-STATUS
           IF  ACCTFILE-STATUS = '00'
           DISPLAY '@@B:31:T'
               SUBTRACT APPL-RESULT FROM APPL-RESULT
           ELSE
           DISPLAY '@@B:31:F'
               ADD 12 TO ZERO GIVING APPL-RESULT
           END-IF
           IF  APPL-AOK
           DISPLAY '@@B:32:T'
               CONTINUE
           ELSE
           DISPLAY '@@B:32:F'
               DISPLAY 'ERROR CLOSING ACCOUNT FILE'
               MOVE ACCTFILE-STATUS TO IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=9000-ACCTFILE-CLOSE:TO=9910-DISP'
               PERFORM 9910-DISPLAY-IO-STATUS
           DISPLAY 'SPECTER-CALL:FROM=9000-ACCTFILE-CLOSE:TO=9999-ABEN'
               PERFORM 9999-ABEND-PROGRAM
           END-IF
           EXIT.

       9999-ABEND-PROGRAM.
           DISPLAY 'SPECTER-TRACE:9999-ABEND-PROGRAM'.
           DISPLAY 'ABENDING PROGRAM'
           MOVE 0 TO TIMING
           MOVE 999 TO ABCODE
      *    CALL 'CEE3ABD' USING ABCODE, TIMING.
           DISPLAY 'SPECTER-MOCK:CALL:CEE3ABD'
           DISPLAY 'SPECTER-CALL:FROM=9999-ABEND-PROGRAM:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:33:T'
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:33:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=9999-ABEND-PROGRAM:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           MOVE MOCK-NUM-STATUS TO RETURN-CODE.
      * SPECTER: neutralized for coverage
           CONTINUE.

      *****************************************************************
       9910-DISPLAY-IO-STATUS.
           DISPLAY 'SPECTER-TRACE:9910-DISPLAY-IO-STATUS'.
           IF  IO-STATUS NOT NUMERIC
           OR  IO-STAT1 = '9'
           DISPLAY '@@B:34:T'
               MOVE IO-STAT1 TO IO-STATUS-04(1:1)
               MOVE 0        TO TWO-BYTES-BINARY
               MOVE IO-STAT2 TO TWO-BYTES-RIGHT
               MOVE TWO-BYTES-BINARY TO IO-STATUS-0403
               DISPLAY 'FILE STATUS IS: NNNN' IO-STATUS-04
           ELSE
           DISPLAY '@@B:34:F'
               MOVE '0000' TO IO-STATUS-04
               MOVE IO-STATUS TO IO-STATUS-04(3:2)
               DISPLAY 'FILE STATUS IS: NNNN' IO-STATUS-04
           END-IF
           EXIT.

      * SPECTER: exit paragraph for CICS RETURN/XCTL
       SPECTER-EXIT-PARA.
           CLOSE MOCK-FILE
           STOP RUN.

      * SPECTER: read init records from mock file
       SPECTER-READ-INIT-VARS.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:35:T'
              GO TO SPECTER-INIT-DONE
           ELSE
           DISPLAY '@@B:35:F'
           END-IF
           IF MOCK-OP-KEY(1:5) = 'INIT:'
           DISPLAY '@@B:36:T'
             EVALUATE MOCK-OP-KEY(6:25)
               WHEN 'ACCTFILE-STATUS          '
           DISPLAY '@@B:37:W1'
                 MOVE MOCK-ALPHA-STATUS TO ACCTFILE-STATUS
               WHEN 'OUTFILE-STATUS           '
           DISPLAY '@@B:37:W2'
                 MOVE MOCK-ALPHA-STATUS TO OUTFILE-STATUS
               WHEN 'ARRYFILE-STATUS          '
           DISPLAY '@@B:37:W3'
                 MOVE MOCK-ALPHA-STATUS TO ARRYFILE-STATUS
               WHEN 'VBRCFILE-STATUS          '
           DISPLAY '@@B:37:W4'
                 MOVE MOCK-ALPHA-STATUS TO VBRCFILE-STATUS
               WHEN 'IO-STATUS                '
           DISPLAY '@@B:37:W5'
                 MOVE MOCK-ALPHA-STATUS TO IO-STATUS
               WHEN 'APPL-RESULT              '
           DISPLAY '@@B:37:W6'
                 MOVE MOCK-ALPHA-STATUS TO APPL-RESULT
               WHEN 'END-OF-FILE              '
           DISPLAY '@@B:37:W7'
                 MOVE MOCK-ALPHA-STATUS TO END-OF-FILE
               WHEN 'WS-RECD-LEN              '
           DISPLAY '@@B:37:W8'
                 MOVE MOCK-ALPHA-STATUS TO WS-RECD-LEN
               WHEN 'ABCODE                   '
           DISPLAY '@@B:37:W9'
                 MOVE MOCK-ALPHA-STATUS TO ABCODE
               WHEN 'TIMING                   '
           DISPLAY '@@B:37:W10'
                 MOVE MOCK-ALPHA-STATUS TO TIMING
               WHEN 'ACCT-ID                  '
           DISPLAY '@@B:37:W11'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-ID
               WHEN 'ACCT-ACTIVE-STATUS       '
           DISPLAY '@@B:37:W12'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-ACTIVE-STATUS
               WHEN 'ACCT-CURR-BAL            '
           DISPLAY '@@B:37:W13'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-CURR-BAL
               WHEN 'ACCT-CREDIT-LIMIT        '
           DISPLAY '@@B:37:W14'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-CREDIT-LIMIT
               WHEN 'ACCT-CASH-CREDIT-LIMIT   '
           DISPLAY '@@B:37:W15'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-CASH-CREDIT-LIMIT
               WHEN 'ACCT-OPEN-DATE           '
           DISPLAY '@@B:37:W16'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-OPEN-DATE
               WHEN 'ACCT-EXPIRAION-DATE      '
           DISPLAY '@@B:37:W17'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-EXPIRAION-DATE
               WHEN 'ACCT-REISSUE-DATE        '
           DISPLAY '@@B:37:W18'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-REISSUE-DATE
               WHEN 'ACCT-CURR-CYC-CREDIT     '
           DISPLAY '@@B:37:W19'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-CURR-CYC-CREDIT
               WHEN 'ACCT-CURR-CYC-DEBIT      '
           DISPLAY '@@B:37:W20'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-CURR-CYC-DEBIT
               WHEN 'ACCT-ADDR-ZIP            '
           DISPLAY '@@B:37:W21'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-ADDR-ZIP
               WHEN 'ACCT-GROUP-ID            '
           DISPLAY '@@B:37:W22'
                 MOVE MOCK-ALPHA-STATUS TO ACCT-GROUP-ID
               WHEN 'FD-ACCT-ID               '
           DISPLAY '@@B:37:W23'
                 MOVE MOCK-NUM-STATUS TO FD-ACCT-ID
               WHEN 'FD-ACCT-DATA             '
           DISPLAY '@@B:37:W24'
                 MOVE MOCK-ALPHA-STATUS TO FD-ACCT-DATA
               WHEN 'OUT-ACCT-ID              '
           DISPLAY '@@B:37:W25'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-ID
               WHEN 'OUT-ACCT-ACTIVE-STATUS   '
           DISPLAY '@@B:37:W26'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-ACTIVE-STATUS
               WHEN 'OUT-ACCT-CURR-BAL        '
           DISPLAY '@@B:37:W27'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-BAL
               WHEN 'OUT-ACCT-CREDIT-LIMIT    '
           DISPLAY '@@B:37:W28'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CREDIT-LIMIT
               WHEN 'OUT-ACCT-CASH-CREDIT-LIMI'
           DISPLAY '@@B:37:W29'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CASH-CREDIT-LIMIT
               WHEN 'OUT-ACCT-OPEN-DATE       '
           DISPLAY '@@B:37:W30'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-OPEN-DATE
               WHEN 'OUT-ACCT-EXPIRAION-DATE  '
           DISPLAY '@@B:37:W31'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-EXPIRAION-DATE
               WHEN 'OUT-ACCT-REISSUE-DATE    '
           DISPLAY '@@B:37:W32'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-REISSUE-DATE
               WHEN 'OUT-ACCT-CURR-CYC-CREDIT '
           DISPLAY '@@B:37:W33'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-CYC-CREDIT
               WHEN 'OUT-ACCT-CURR-CYC-DEBIT  '
           DISPLAY '@@B:37:W34'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-CYC-DEBIT
               WHEN 'OUT-ACCT-GROUP-ID        '
           DISPLAY '@@B:37:W35'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-GROUP-ID
               WHEN 'ARR-ACCT-ID              '
           DISPLAY '@@B:37:W36'
                 MOVE MOCK-NUM-STATUS TO ARR-ACCT-ID
               WHEN 'ARR-FILLER               '
           DISPLAY '@@B:37:W37'
                 MOVE MOCK-ALPHA-STATUS TO ARR-FILLER
               WHEN 'VBR-REC                  '
           DISPLAY '@@B:37:W38'
                 MOVE MOCK-ALPHA-STATUS TO VBR-REC
             END-EVALUATE
             GO TO SPECTER-READ-INIT-VARS
           ELSE
           DISPLAY '@@B:36:F'
           END-IF.
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-INIT-DONE.
           CONTINUE.

      * SPECTER: read the next mock record, honoring pending payload data
       SPECTER-NEXT-MOCK-RECORD.
           IF MOCK-PENDING-FLAG = 'Y'
           DISPLAY '@@B:38:T'
             MOVE MOCK-PENDING-RECORD TO MOCK-RECORD
             MOVE 'N' TO MOCK-PENDING-FLAG
             MOVE 'N' TO MOCK-EOF-FLAG
           ELSE
           DISPLAY '@@B:38:F'
             MOVE 'N' TO MOCK-EOF-FLAG
             READ MOCK-FILE INTO MOCK-RECORD
              AT END
                MOVE 'Y' TO MOCK-EOF-FLAG
                MOVE SPACES TO MOCK-OP-KEY
                MOVE SPACES TO MOCK-ALPHA-STATUS
                MOVE 0 TO MOCK-NUM-STATUS
             END-READ
           END-IF
      * SPECTER synthetic EOF: an `EOF:` op key acts as an
      * on-demand EOF trigger so coverage-mode tests can fire
      * `IF MOCK-EOF-FLAG = 'Y'` :T probes at any read site.
      * Stream-position-controlled by the test deck; Java
      * ignores unmatched op keys, so parity holds.
           IF MOCK-OP-KEY(1:4) = 'EOF:'
           DISPLAY '@@B:39:T'
             MOVE 'Y' TO MOCK-EOF-FLAG
             MOVE SPACES TO MOCK-OP-KEY
             MOVE SPACES TO MOCK-ALPHA-STATUS
             MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:39:F'
           END-IF.

      * SPECTER: apply trailing SET:<var> payload records for the current mock op
       SPECTER-APPLY-MOCK-PAYLOAD.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:40:T'
              GO TO SPECTER-PAYLOAD-DONE
           ELSE
           DISPLAY '@@B:40:F'
           END-IF
           IF MOCK-OP-KEY(1:4) = 'SET:'
           DISPLAY '@@B:41:T'
             EVALUATE MOCK-OP-KEY(5:26)
               WHEN 'FD-ACCT-ID                '
           DISPLAY '@@B:42:W1'
                 MOVE MOCK-NUM-STATUS TO FD-ACCT-ID
               WHEN 'FD-ACCT-DATA              '
           DISPLAY '@@B:42:W2'
                 MOVE MOCK-ALPHA-STATUS TO FD-ACCT-DATA
               WHEN 'OUT-ACCT-ID               '
           DISPLAY '@@B:42:W3'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-ID
               WHEN 'OUT-ACCT-ACTIVE-STATUS    '
           DISPLAY '@@B:42:W4'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-ACTIVE-STATUS
               WHEN 'OUT-ACCT-CURR-BAL         '
           DISPLAY '@@B:42:W5'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-BAL
               WHEN 'OUT-ACCT-CREDIT-LIMIT     '
           DISPLAY '@@B:42:W6'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CREDIT-LIMIT
               WHEN 'OUT-ACCT-CASH-CREDIT-LIMIT'
           DISPLAY '@@B:42:W7'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CASH-CREDIT-LIMIT
               WHEN 'OUT-ACCT-OPEN-DATE        '
           DISPLAY '@@B:42:W8'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-OPEN-DATE
               WHEN 'OUT-ACCT-EXPIRAION-DATE   '
           DISPLAY '@@B:42:W9'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-EXPIRAION-DATE
               WHEN 'OUT-ACCT-REISSUE-DATE     '
           DISPLAY '@@B:42:W10'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-REISSUE-DATE
               WHEN 'OUT-ACCT-CURR-CYC-CREDIT  '
           DISPLAY '@@B:42:W11'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-CYC-CREDIT
               WHEN 'OUT-ACCT-CURR-CYC-DEBIT   '
           DISPLAY '@@B:42:W12'
                 MOVE MOCK-NUM-STATUS TO OUT-ACCT-CURR-CYC-DEBIT
               WHEN 'OUT-ACCT-GROUP-ID         '
           DISPLAY '@@B:42:W13'
                 MOVE MOCK-ALPHA-STATUS TO OUT-ACCT-GROUP-ID
               WHEN 'ARR-ACCT-ID               '
           DISPLAY '@@B:42:W14'
                 MOVE MOCK-NUM-STATUS TO ARR-ACCT-ID
               WHEN 'ARR-FILLER                '
           DISPLAY '@@B:42:W15'
                 MOVE MOCK-ALPHA-STATUS TO ARR-FILLER
               WHEN 'VBR-REC                   '
           DISPLAY '@@B:42:W16'
                 MOVE MOCK-ALPHA-STATUS TO VBR-REC
               WHEN 'OUTFILE-STATUS            '
           DISPLAY '@@B:138:W17'
                 MOVE MOCK-ALPHA-STATUS TO OUTFILE-STATUS
               WHEN 'ARRYFILE-STATUS           '
           DISPLAY '@@B:138:W18'
                 MOVE MOCK-ALPHA-STATUS TO ARRYFILE-STATUS
               WHEN OTHER
           DISPLAY '@@B:42:WO'
                 CONTINUE
             END-EVALUATE
             GO TO SPECTER-APPLY-MOCK-PAYLOAD
           ELSE
           DISPLAY '@@B:41:F'
           END-IF
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-PAYLOAD-DONE.
           CONTINUE.
